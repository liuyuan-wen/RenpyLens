"""Local and cloud recognition adapters. Coordinates always refer to input pixels."""
import base64
from datetime import datetime, timezone
import hashlib
import hmac
from io import BytesIO
import json
import threading
import time
import httpx
from PIL import Image
from ocr import OcrBlock, OcrError, ordered_blocks
from ocr.settings import normalize_ocr
from ocr.pipeline import read_image, prepare_image, process_blocks
from request_policy import parse_retry_after


def rectangle(x, y, w, h):
    return [[x,y],[x+w,y],[x+w,y+h],[x,y+h]]


def check_response(response):
    if response.status_code == 429:
        value = response.headers.get('retry-after', '5')
        delay = parse_retry_after(value)
        raise OcrError('OCR: HTTP 429', retry_after=delay if delay is not None else 5)
    if response.status_code in (401,403):
        raise OcrError('OCR: HTTP ' + str(response.status_code), pause=True)
    response.raise_for_status()
    return response.json()


def cloud_image(image, max_bytes=3*1024*1024):
    """Fit the dedicated APIs' image budget and retain the inverse pixel scale."""
    original = image.size
    while True:
        output = BytesIO()
        image.save(output,format='JPEG',quality=88)
        if len(output.getvalue()) <= max_bytes:
            return output.getvalue(), (original[0]/image.width, original[1]/image.height)
        image = image.resize((max(1,image.width*3//4),max(1,image.height*3//4)),Image.Resampling.LANCZOS)


def load_local_runtime():
    """Load inference dependencies without initializing models or downloading files."""
    from rapidocr import RapidOCR, OCRVersion, ModelType
    import numpy as np
    import onnxruntime
    return RapidOCR, OCRVersion, ModelType, np


class Recognizer:
    def __init__(self, models):
        self.models = models
        self._local = None
        self._local_key = None
        self._local_lock = threading.Lock()
        self._baidu_token = ('', 0, '')
        from .http_client import CloudHttp
        self._client = CloudHttp()

    def local(self, image, cancel, progress, *, detect_only=False, recognition=None):
        RapidOCR, OCRVersion, ModelType, np = load_local_runtime()
        try:
            self.models.ensure(['det'] if detect_only else ['det','rec'], cancel, progress)
        finally:
            progress('',0,0)
        with self._local_lock:
            options = recognition or normalize_ocr({})['recognition']
            key = (detect_only, options['box_threshold'], options['unclip_ratio'])
            if self._local is None or self._local_key != key:
                self._local = RapidOCR(params={
                    'Global.use_cls': False,
                    'Global.use_rec': not detect_only,
                    'Global.text_score': 0.0,
                    'Det.box_thresh': options['box_threshold'],
                    'Det.unclip_ratio': options['unclip_ratio'],
                    'Global.model_root_dir': str(self.models.root),
                    'Det.ocr_version': OCRVersion.PPOCRV6, 'Det.model_type': ModelType.SMALL,
                    'Rec.ocr_version': OCRVersion.PPOCRV6, 'Rec.model_type': ModelType.SMALL,
                    'Det.model_path': str(self.models.path('det')),
                    'Rec.model_path': str(self.models.path('rec')),
                    'EngineConfig.onnxruntime.use_cuda': False,
                })
                self._local_key = key
            if cancel.is_set():
                raise InterruptedError()
            result = self._local(np.array(image.convert('RGB'))[:,:,::-1], use_cls=False, use_rec=not detect_only)
        boxes = getattr(result, 'boxes', None)
        if boxes is None:
            return []
        texts = getattr(result, 'txts', None)
        scores = getattr(result, 'scores', None)
        return [OcrBlock(str(i), texts[i] if texts is not None else '', box.tolist(), i,
                         float(scores[i]) if scores is not None else None) for i,box in enumerate(boxes)]

    def recognize(self, png, settings, cancel, progress=lambda *_:None, *, details=False):
        settings = {**settings, **normalize_ocr(settings)}
        image, inverse = prepare_image(read_image(png), settings['image'])
        provider = settings['provider']
        if provider == 'local':
            blocks = self.local(image, cancel, progress, recognition=settings['recognition'])
        else:
            client = self._client.scoped(cancel)
            if provider == 'openai':
                blocks = self.vision(image, settings, client, cancel, progress)
            elif provider == 'baidu':
                data,scale = cloud_image(image)
                blocks = self.baidu(data, settings, client)
            elif provider == 'tencent':
                data,scale = cloud_image(image)
                blocks = self.tencent(data, settings, client)
            else:
                raise ValueError('Unknown OCR provider')
            if provider in ('baidu','tencent'):
                for block in blocks:
                    block.polygon = [[x*scale[0],y*scale[1]] for x,y in block.polygon]
        if cancel.is_set():
            raise InterruptedError()
        blocks = ordered_blocks(blocks,merge=False,direction=settings['recognition']['direction'],join_words=False)
        result = process_blocks(blocks, settings)
        # Read the corrected orientation, then map both result sets to the crop.
        for block in blocks + result:
            block.polygon = [inverse(x,y) for x,y in block.polygon]
        return (blocks, result) if details else result

    def vision(self, image, settings, client, cancel, progress):
        cfg = settings['openai']
        if not cfg['url'].strip() or not cfg['model'].strip():
            raise OcrError('OCR: endpoint / model required', pause=True)
        blocks = self.local(image, cancel, progress, detect_only=True, recognition=settings['recognition'])
        if not blocks:
            return []
        contract = (
            'Transcribe all original text in each numbered image, including mixed languages. Do not translate. '
            'Return only JSON: {"blocks":[{"id":"0","text":"..."}]}. '
            'Preserve line breaks. Return every supplied ID, with empty text if unreadable.')
        content = [{'type':'text','text':'Recognition preferences: '+cfg.get('instructions','')}]
        for block in blocks:
            x,y,r,b = block.rect
            crop = image.crop((max(0,int(x)-3),max(0,int(y)-3),min(image.width,int(r)+3),min(image.height,int(b)+3)))
            data = BytesIO(); crop.save(data, format='PNG')
            content.extend([{'type':'text','text':'Image ID: '+block.id},
                {'type':'image_url','image_url':{'url':'data:image/png;base64,'+base64.b64encode(data.getvalue()).decode()}}])
        url = cfg['url'].rstrip('/')
        if not url.endswith('/chat/completions'):
            url += '/chat/completions'
        body = check_response(client.post(url, timeout=settings.get('timeout_seconds') or 120, headers={'Authorization':'Bearer '+cfg['api_key']},
            json={'model':cfg['model'],'messages':[{'role':'system','content':contract},{'role':'user','content':content}],
                  'temperature':0,'max_tokens':cfg.get('max_tokens',4096)}))
        text = body['choices'][0]['message']['content'].strip()
        if text.startswith('```'):
            text = text.split('\n',1)[1].rsplit('```',1)[0]
        rows = json.loads(text)['blocks']
        indexed = {str(row['id']): row['text'] for row in rows}
        if len(indexed) != len(rows) or set(indexed) != {b.id for b in blocks} or any(not isinstance(v,str) for v in indexed.values()):
            raise OcrError('OCR: invalid numbered vision response')
        for block in blocks:
            block.source = indexed[block.id]
        return blocks

    def baidu(self, png, settings, client):
        cfg = settings['baidu']
        if not cfg['api_key'] or not cfg['secret_key']:
            raise OcrError('OCR: API Key / Secret Key required', pause=True)
        signature = hashlib.sha256((cfg['api_key']+':'+cfg['secret_key']).encode()).hexdigest()
        token, expiry, key = self._baidu_token
        if key != signature or time.time() >= expiry:
            body = check_response(client.post('https://aip.baidubce.com/oauth/2.0/token', timeout=settings.get('timeout_seconds') or 120, data={
                'grant_type':'client_credentials','client_id':cfg['api_key'],'client_secret':cfg['secret_key']}))
            if 'access_token' not in body:
                raise OcrError(str(body.get('error_description',body.get('error','OCR token error'))), pause=True)
            token = body['access_token']
            self._baidu_token = (token,time.time()+int(body.get('expires_in',3600))-60,signature)
        body = check_response(client.post('https://aip.baidubce.com/rest/2.0/ocr/v1/general', timeout=settings.get('timeout_seconds') or 120,
            params={'access_token':token}, data={'image':base64.b64encode(png).decode(),'detect_direction':'true',
                'vertexes_location':'true','probability':'true','language_type':{
                    'auto':'auto_detect','English':'ENG','日本語':'JAP','한국어':'KOR','Русский':'RUS',
                    'Français':'FRE','Deutsch':'GER','Español':'SPA','Português':'POR','Italiano':'ITA',
                }.get(settings.get('source_lang','auto'),'CHN_ENG')}))
        if 'error_code' in body:
            code = body['error_code']
            raise OcrError(str(body.get('error_msg',code)), pause=code in (6,14,17,110,111), retry_after=5 if code in (18,19) else 0)
        blocks = []
        for i,row in enumerate(body.get('words_result',[])):
            loc = row['location']
            vertices = row.get('vertexes_location')
            polygon = [[p['x'],p['y']] for p in vertices] if vertices else rectangle(loc['left'],loc['top'],loc['width'],loc['height'])
            blocks.append(OcrBlock(str(i),row['words'],polygon,i,row.get('probability',{}).get('average')))
        return blocks

    def tencent(self, png, settings, client):
        cfg = settings['tencent']
        if not cfg['secret_id'] or not cfg['secret_key']:
            raise OcrError('OCR: SecretId / SecretKey required', pause=True)
        host, service, action = 'ocr.tencentcloudapi.com', 'ocr', 'GeneralBasicOCR'
        timestamp = int(time.time()); date = datetime.fromtimestamp(timestamp,timezone.utc).strftime('%Y-%m-%d')
        language = {'简体中文':'zh','繁體中文':'zh','English':'en','日本語':'jap','한국어':'kor',
                    'Русский':'rus','Français':'fre','Deutsch':'ger','Español':'spa','Português':'por',
                    'Italiano':'ita','Tiếng Việt':'vie','ไทย':'tha','العربية':'ara'}
        payload = json.dumps({'ImageBase64':base64.b64encode(png).decode(),
                             'LanguageType':language.get(settings.get('source_lang','auto'),'auto')},separators=(',',':'))
        digest = lambda value: hashlib.sha256(value.encode()).hexdigest()
        headers = 'content-type:application/json; charset=utf-8\nhost:'+host+'\n'
        canonical = 'POST\n/\n\n'+headers+'\ncontent-type;host\n'+digest(payload)
        scope = date+'/'+service+'/tc3_request'
        sign_text = 'TC3-HMAC-SHA256\n'+str(timestamp)+'\n'+scope+'\n'+digest(canonical)
        sign = lambda key,value: hmac.new(key,value.encode(),hashlib.sha256).digest()
        signing = sign(sign(sign(('TC3'+cfg['secret_key']).encode(),date),service),'tc3_request')
        signature = hmac.new(signing,sign_text.encode(),hashlib.sha256).hexdigest()
        authorization = f'TC3-HMAC-SHA256 Credential={cfg["secret_id"]}/{scope}, SignedHeaders=content-type;host, Signature={signature}'
        body = check_response(client.post('https://'+host, timeout=settings.get('timeout_seconds') or 120, content=payload.encode(),headers={
            'Content-Type':'application/json; charset=utf-8','Authorization':authorization,
            'X-TC-Action':action,'X-TC-Timestamp':str(timestamp),'X-TC-Version':'2018-11-19','X-TC-Region':cfg['region']}))['Response']
        if 'Error' in body:
            error = body['Error']; code = error['Code']
            raise OcrError(error['Message'],pause=code.startswith(('AuthFailure','UnauthorizedOperation','ResourceUnavailable')),retry_after=5 if code.startswith('RequestLimitExceeded') else 0)
        return [OcrBlock(str(i),row['DetectedText'],[[p['X'],p['Y']] for p in row['Polygon']],i,row.get('Confidence',0)/100)
                for i,row in enumerate(body.get('TextDetections',[]))]

    def list_models(self, settings):
        cfg = settings['openai']
        url = cfg['url'].rstrip('/').removesuffix('/chat/completions') + '/models'
        from renpylens_sdk.contracts import call_cancelled
        body = check_response(self._client.scoped(call_cancelled.get()).get(url,
            headers={'Authorization':'Bearer '+cfg['api_key']}, timeout=settings.get('timeout_seconds') or 120))
        return sorted({row['id'] for row in body['data'] if isinstance(row.get('id'),str)})

    def close(self):
        self._client.close()

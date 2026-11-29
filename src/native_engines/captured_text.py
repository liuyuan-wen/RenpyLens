"""Shared protocol mapping for display-only native text observers."""
from unity_bridge import UnityBridge


def single_typeface(faces, source):
    faces = iter(faces)
    family = next(faces, None)
    if not isinstance(family, str) or not family.strip() or len(family) > 63 or any(face != family for face in faces):
        return {}
    return {'font':{'id':source + ':' + family, 'family':family}}


class CapturedTextBridge(UnityBridge):
    engine = ""
    script_dependencies = ('UnityTextEvents.js',)

    def _packet(self, payload):
        packet = super()._packet(payload)
        if packet is not None:
            packet["engine"] = self.engine
            if packet["type"] == "current" and payload.get('typography'):
                packet["current_segment"]["typography"] = payload['typography']
            if packet["type"] == "current" and packet.get('screen_text') and payload.get('screen_route'):
                candidates = payload.get('prefetch', [])[:self.prefetch_count]
                if not packet['menu_active']:
                    packet['location'] = payload['location']
                    if candidates:
                        packet.update(verified_screen_prefetch=True,
                                      prefetch=[{**row, 'screen_text':True} for row in candidates])
        return packet

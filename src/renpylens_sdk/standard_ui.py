"""Common standard UI captions, matched as whole labels in confirmed UI contexts."""
from functools import lru_cache
import re

LABELS = (
    'Start', 'Load', 'Save', 'Return', 'Back', 'Preferences', 'History',
    'Skip', 'Auto', 'Quick Save', 'Quick Load', 'Main Menu', 'Quit', 'Yes',
    'No', 'Help', 'About', 'Next', 'Previous', 'Continue', 'Resume',
    'New Game', 'Cancel', 'OK', 'Confirm', 'Close', 'Apply', 'Window',
    'Fullscreen', 'Mute All', 'Unseen Text', 'After Choices', 'End Replay', 'Enable', 'Disable',
    'On', 'Off', 'Display', 'Text Speed', 'Auto-Forward Time', 'Music Volume', 'Sound Volume',
    'Voice Volume', 'Rollback Side', 'Language', 'Test', 'Left', 'Right',
)
_ROWS = {
    '简体中文':'开始|读取|保存|返回|后退|设置|历史|快进|自动|快速保存|快速读取|主菜单|退出|是|否|帮助|关于|下一步|上一步|继续|继续游戏|新游戏|取消|确定|确认|关闭|应用|窗口|全屏|全部静音|未读文本|选择之后|结束回放|启用|禁用|开|关|显示|文字速度|自动前进时间|音乐音量|音效音量|语音音量|回滚区域|语言|测试|左侧|右侧',
    '繁體中文':'開始|讀取|儲存|返回|上一步|偏好設定|歷史紀錄|跳過|自動|快速儲存|快速讀取|主選單|離開|是|否|說明|關於|下一步|上一步|繼續|繼續遊戲|新遊戲|取消|確定|確認|關閉|套用|視窗|全螢幕|全部靜音|未讀文字|選擇之後|結束重播|啟用|停用|開|關|顯示|文字速度|自動前進時間|音樂音量|音效音量|語音音量|回溯區域|語言|測試|左側|右側',
    'English':'Start|Load|Save|Return|Back|Preferences|History|Skip|Auto|Quick Save|Quick Load|Main Menu|Quit|Yes|No|Help|About|Next|Previous|Continue|Resume|New Game|Cancel|OK|Confirm|Close|Apply|Window|Fullscreen|Mute All|Unseen Text|After Choices|End Replay|Enable|Disable|On|Off|Display|Text Speed|Auto-Forward Time|Music Volume|Sound Volume|Voice Volume|Rollback Side|Language|Test|Left|Right',
    '日本語':'はじめから|ロード|セーブ|戻る|前に戻る|環境設定|履歴|スキップ|オート|クイックセーブ|クイックロード|タイトルへ|終了|はい|いいえ|ヘルプ|このゲームについて|次へ|前へ|続ける|再開|ニューゲーム|キャンセル|OK|確認|閉じる|適用|ウィンドウ|フルスクリーン|すべてミュート|未読テキスト|選択肢の後|リプレイ終了|有効|無効|オン|オフ|表示|文字表示速度|オート待ち時間|音楽音量|効果音音量|ボイス音量|ロールバック領域|言語|テスト|左|右',
    '한국어':'시작|불러오기|저장|돌아가기|뒤로|환경 설정|기록|건너뛰기|자동|빠른 저장|빠른 불러오기|메인 메뉴|종료|예|아니요|도움말|정보|다음|이전|계속|게임 재개|새 게임|취소|확인|확정|닫기|적용|창 모드|전체 화면|모두 음소거|읽지 않은 텍스트|선택지 이후|다시 보기 종료|활성화|비활성화|켜기|끄기|화면|텍스트 속도|자동 진행 시간|음악 음량|효과음 음량|음성 음량|되감기 영역|언어|테스트|왼쪽|오른쪽',
    'Français':'Commencer|Charger|Sauvegarder|Retour|Revenir|Préférences|Historique|Passer|Automatique|Sauvegarde rapide|Chargement rapide|Menu principal|Quitter|Oui|Non|Aide|À propos|Suivant|Précédent|Continuer|Reprendre|Nouvelle partie|Annuler|OK|Confirmer|Fermer|Appliquer|Fenêtre|Plein écran|Tout couper|Texte non lu|Après les choix|Terminer la relecture|Activer|Désactiver|Activé|Désactivé|Affichage|Vitesse du texte|Délai de lecture automatique|Volume de la musique|Volume des effets|Volume des voix|Zone de retour arrière|Langue|Tester|Gauche|Droite',
    'Deutsch':'Starten|Laden|Speichern|Zurückkehren|Zurück|Einstellungen|Verlauf|Überspringen|Automatisch|Schnellspeichern|Schnellladen|Hauptmenü|Beenden|Ja|Nein|Hilfe|Über|Weiter|Zurück|Fortsetzen|Spiel fortsetzen|Neues Spiel|Abbrechen|OK|Bestätigen|Schließen|Übernehmen|Fenster|Vollbild|Alles stummschalten|Ungelesener Text|Nach Entscheidungen|Wiederholung beenden|Aktivieren|Deaktivieren|Ein|Aus|Anzeige|Textgeschwindigkeit|Auto-Weiter-Zeit|Musiklautstärke|Effektlautstärke|Sprachlautstärke|Rückspulbereich|Sprache|Testen|Links|Rechts',
    'Español':'Comenzar|Cargar|Guardar|Regresar|Atrás|Preferencias|Historial|Saltar|Automático|Guardado rápido|Carga rápida|Menú principal|Salir|Sí|No|Ayuda|Acerca de|Siguiente|Anterior|Continuar|Reanudar|Nueva partida|Cancelar|Aceptar|Confirmar|Cerrar|Aplicar|Ventana|Pantalla completa|Silenciar todo|Texto no leído|Después de las elecciones|Terminar repetición|Activar|Desactivar|Activado|Desactivado|Pantalla|Velocidad del texto|Tiempo de avance automático|Volumen de música|Volumen de efectos|Volumen de voces|Zona de retroceso|Idioma|Probar|Izquierda|Derecha',
    'Português':'Iniciar|Carregar|Salvar|Retornar|Voltar|Preferências|Histórico|Pular|Automático|Salvamento rápido|Carregamento rápido|Menu principal|Sair|Sim|Não|Ajuda|Sobre|Próximo|Anterior|Continuar|Retomar|Novo jogo|Cancelar|OK|Confirmar|Fechar|Aplicar|Janela|Tela cheia|Silenciar tudo|Texto não lido|Após escolhas|Encerrar repetição|Ativar|Desativar|Ligado|Desligado|Exibição|Velocidade do texto|Tempo de avanço automático|Volume da música|Volume dos efeitos|Volume das vozes|Área de retrocesso|Idioma|Testar|Esquerda|Direita',
    'Русский':'Начать|Загрузить|Сохранить|Вернуться|Назад|Настройки|История|Пропустить|Авто|Быстрое сохранение|Быстрая загрузка|Главное меню|Выйти|Да|Нет|Помощь|Об игре|Далее|Назад|Продолжить|Вернуться в игру|Новая игра|Отмена|ОК|Подтвердить|Закрыть|Применить|Окно|Полный экран|Выключить весь звук|Непрочитанный текст|После выборов|Завершить повтор|Включить|Отключить|Вкл.|Выкл.|Экран|Скорость текста|Время автоперехода|Громкость музыки|Громкость эффектов|Громкость голоса|Область отката|Язык|Проверить|Слева|Справа',
    'Italiano':'Inizia|Carica|Salva|Ritorna|Indietro|Preferenze|Cronologia|Salta|Automatico|Salvataggio rapido|Caricamento rapido|Menu principale|Esci|Sì|No|Aiuto|Informazioni|Avanti|Indietro|Continua|Riprendi|Nuova partita|Annulla|OK|Conferma|Chiudi|Applica|Finestra|Schermo intero|Disattiva tutto audio|Testo non letto|Dopo le scelte|Termina replay|Attiva|Disattiva|Attivo|Disattivo|Schermo|Velocità del testo|Tempo di avanzamento automatico|Volume della musica|Volume degli effetti|Volume delle voci|Area di riavvolgimento|Lingua|Prova|Sinistra|Destra',
    'ไทย':'เริ่ม|โหลด|บันทึก|กลับไป|ย้อนกลับ|การตั้งค่า|ประวัติ|ข้าม|อัตโนมัติ|บันทึกด่วน|โหลดด่วน|เมนูหลัก|ออก|ใช่|ไม่|ช่วยเหลือ|เกี่ยวกับ|ถัดไป|ก่อนหน้า|ดำเนินต่อ|เล่นต่อ|เกมใหม่|ยกเลิก|ตกลง|ยืนยัน|ปิด|นำไปใช้|หน้าต่าง|เต็มหน้าจอ|ปิดเสียงทั้งหมด|ข้อความที่ยังไม่อ่าน|หลังตัวเลือก|จบการเล่นซ้ำ|เปิดใช้งาน|ปิดใช้งาน|เปิด|ปิด|การแสดงผล|ความเร็วข้อความ|เวลาเดินหน้าอัตโนมัติ|ระดับเสียงเพลง|ระดับเสียงเอฟเฟกต์|ระดับเสียงพากย์|พื้นที่ย้อนกลับ|ภาษา|ทดสอบ|ซ้าย|ขวา',
    'Tiếng Việt':'Bắt đầu|Tải|Lưu|Trở về|Quay lại|Tùy chọn|Lịch sử|Bỏ qua|Tự động|Lưu nhanh|Tải nhanh|Trình đơn chính|Thoát|Có|Không|Trợ giúp|Giới thiệu|Tiếp theo|Trước|Tiếp tục|Tiếp tục trò chơi|Trò chơi mới|Hủy|Đồng ý|Xác nhận|Đóng|Áp dụng|Cửa sổ|Toàn màn hình|Tắt mọi âm thanh|Văn bản chưa đọc|Sau lựa chọn|Kết thúc phát lại|Bật tính năng|Tắt tính năng|Bật|Tắt|Hiển thị|Tốc độ văn bản|Thời gian tự động chuyển tiếp|Âm lượng nhạc|Âm lượng hiệu ứng|Âm lượng giọng nói|Vùng tua lại|Ngôn ngữ|Thử|Trái|Phải',
    'Bahasa Indonesia':'Mulai|Muat|Simpan|Kembali ke permainan|Kembali|Pengaturan|Riwayat|Lewati|Otomatis|Simpan cepat|Muat cepat|Menu utama|Keluar|Ya|Tidak|Bantuan|Tentang|Berikutnya|Sebelumnya|Lanjutkan|Lanjutkan permainan|Permainan baru|Batal|OK|Konfirmasi|Tutup|Terapkan|Jendela|Layar penuh|Bisukan semua|Teks belum dibaca|Setelah pilihan|Akhiri putar ulang|Aktifkan|Nonaktifkan|Aktif|Nonaktif|Tampilan|Kecepatan teks|Waktu maju otomatis|Volume musik|Volume efek|Volume suara|Area mundur|Bahasa|Uji|Kiri|Kanan',
    'العربية':'ابدأ|تحميل|حفظ|عودة إلى اللعبة|رجوع|التفضيلات|السجل|تخطي|تلقائي|حفظ سريع|تحميل سريع|القائمة الرئيسية|خروج|نعم|لا|مساعدة|حول|التالي|السابق|متابعة|استئناف اللعبة|لعبة جديدة|إلغاء|موافق|تأكيد|إغلاق|تطبيق|نافذة|ملء الشاشة|كتم الكل|نص غير مقروء|بعد الاختيارات|إنهاء الإعادة|تمكين|تعطيل|تشغيل|إيقاف|العرض|سرعة النص|وقت التقدم التلقائي|مستوى الموسيقى|مستوى المؤثرات|مستوى الأصوات|منطقة الرجوع|اللغة|اختبار|يسار|يمين',
    'Türkçe':'Başla|Yükle|Kaydet|Geri dön|Geri|Tercihler|Geçmiş|Atla|Otomatik|Hızlı kaydet|Hızlı yükle|Ana menü|Çık|Evet|Hayır|Yardım|Hakkında|İleri|Önceki|Devam et|Oyuna devam et|Yeni oyun|İptal|Tamam|Onayla|Kapat|Uygula|Pencere|Tam ekran|Tümünü sessize al|Okunmamış metin|Seçimlerden sonra|Tekrarı bitir|Etkinleştir|Devre dışı bırak|Açık|Kapalı|Görüntü|Metin hızı|Otomatik ilerleme süresi|Müzik sesi|Efekt sesi|Konuşma sesi|Geri sarma alanı|Dil|Test et|Sol|Sağ',
    'Polski':'Rozpocznij|Wczytaj|Zapisz|Powróć|Wstecz|Ustawienia|Historia|Pomiń|Automatycznie|Szybki zapis|Szybkie wczytanie|Menu główne|Wyjdź|Tak|Nie|Pomoc|O grze|Dalej|Poprzedni|Kontynuuj|Wznów grę|Nowa gra|Anuluj|OK|Potwierdź|Zamknij|Zastosuj|Okno|Pełny ekran|Wycisz wszystko|Nieprzeczytany tekst|Po wyborach|Zakończ powtórkę|Włącz funkcję|Wyłącz funkcję|Wł.|Wył.|Ekran|Szybkość tekstu|Czas automatycznego przewijania|Głośność muzyki|Głośność efektów|Głośność głosu|Obszar cofania|Język|Testuj|Lewo|Prawo',
    'Українська':'Почати|Завантажити|Зберегти|Повернутися|Назад|Налаштування|Історія|Пропустити|Авто|Швидке збереження|Швидке завантаження|Головне меню|Вийти|Так|Ні|Допомога|Про гру|Далі|Попередній|Продовжити|Повернутися до гри|Нова гра|Скасувати|ОК|Підтвердити|Закрити|Застосувати|Вікно|Повний екран|Вимкнути весь звук|Непрочитаний текст|Після виборів|Завершити повтор|Увімкнути функцію|Вимкнути функцію|Увімк.|Вимк.|Екран|Швидкість тексту|Час автопереходу|Гучність музики|Гучність ефектів|Гучність голосу|Область відкочування|Мова|Перевірити|Ліворуч|Праворуч',
    'Čeština':'Začít|Načíst|Uložit|Vrátit se|Zpět|Nastavení|Historie|Přeskočit|Automaticky|Rychlé uložení|Rychlé načtení|Hlavní nabídka|Ukončit|Ano|Ne|Nápověda|O hře|Další|Předchozí|Pokračovat|Pokračovat ve hře|Nová hra|Zrušit|OK|Potvrdit|Zavřít|Použít|Okno|Celá obrazovka|Ztlumit vše|Nepřečtený text|Po volbách|Ukončit přehrávání|Povolit|Zakázat|Zapnuto|Vypnuto|Obrazovka|Rychlost textu|Čas automatického posunu|Hlasitost hudby|Hlasitost efektů|Hlasitost hlasu|Oblast návratu|Jazyk|Vyzkoušet|Vlevo|Vpravo',
    'Magyar':'Kezdés|Betöltés|Mentés|Visszatérés|Vissza|Beállítások|Előzmények|Átugrás|Automatikus|Gyorsmentés|Gyorsbetöltés|Főmenü|Kilépés|Igen|Nem|Súgó|Névjegy|Tovább|Előző|Folytatás|Játék folytatása|Új játék|Mégse|OK|Megerősítés|Bezárás|Alkalmaz|Ablak|Teljes képernyő|Minden hang némítása|Olvasatlan szöveg|Választások után|Visszajátszás befejezése|Engedélyezés|Letiltás|Be|Ki|Megjelenítés|Szövegsebesség|Automatikus továbblépés ideje|Zene hangereje|Effektek hangereje|Beszéd hangereje|Visszalépési terület|Nyelv|Teszt|Bal|Jobb',
    'Nederlands':'Starten|Laden|Opslaan|Terugkeren|Terug|Voorkeuren|Geschiedenis|Overslaan|Automatisch|Snel opslaan|Snel laden|Hoofdmenu|Afsluiten|Ja|Nee|Help|Over|Volgende|Vorige|Doorgaan|Spel hervatten|Nieuw spel|Annuleren|OK|Bevestigen|Sluiten|Toepassen|Venster|Volledig scherm|Alles dempen|Ongelezen tekst|Na keuzes|Herhaling beëindigen|Inschakelen|Uitschakelen|Aan|Uit|Weergave|Tekstsnelheid|Automatische voortgangstijd|Muziekvolume|Effectvolume|Stemvolume|Terugspoelgebied|Taal|Testen|Links|Rechts',
    'Svenska':'Starta|Läs in|Spara|Återvänd|Tillbaka|Inställningar|Historik|Hoppa över|Automatiskt|Snabbspara|Snabbläs in|Huvudmeny|Avsluta|Ja|Nej|Hjälp|Om|Nästa|Föregående|Fortsätt|Återuppta spelet|Nytt spel|Avbryt|OK|Bekräfta|Stäng|Verkställ|Fönster|Helskärm|Stäng av allt ljud|Oläst text|Efter val|Avsluta repris|Aktivera|Inaktivera|På|Av|Visning|Texthastighet|Automatisk framstegstid|Musikvolym|Effektvolym|Röstvolym|Område för tillbakaspolning|Språk|Testa|Vänster|Höger',
}
TRANSLATIONS = {language:dict(zip(LABELS, row.split('|'))) for language,row in _ROWS.items()}
assert all(len(row.split('|')) == len(LABELS) for row in _ROWS.values())
_LANGUAGE_NAMES = dict(zip(('zh','zh_tw','en','ja','ko','fr','de','es','pt','ru','it','th','vi','id','ar','tr','pl','uk','cs','hu','nl','sv'), _ROWS))
_LANGUAGE_NAMES.update({'chinese':'简体中文','simplified_chinese':'简体中文','traditional_chinese':'繁體中文',
    'english':'English','japanese':'日本語','korean':'한국어','french':'Français','german':'Deutsch',
    'spanish':'Español','portuguese':'Português','russian':'Русский','italian':'Italiano','thai':'ไทย',
    'vietnamese':'Tiếng Việt','indonesian':'Bahasa Indonesia','arabic':'العربية','turkish':'Türkçe',
    'polish':'Polski','ukrainian':'Українська','czech':'Čeština','hungarian':'Magyar','dutch':'Nederlands','swedish':'Svenska'})


def official_target_language(language):
    """Only an explicit known language name confirms an official target."""
    if not isinstance(language, str) or not language:
        return None
    return language if language in TRANSLATIONS else _LANGUAGE_NAMES.get(language.casefold())


_ALIASES = {
    'quicksave':'Quick Save', 'quickload':'Quick Load', 'mainmenu':'Main Menu',
    'q.save':'Quick Save', 'q.load':'Quick Load', 'prefs':'Preferences',
    'settings':'Preferences', 'options':'Preferences', 'load game':'Load',
    'save game':'Save', 'quit game':'Quit', 'exit':'Quit', 'menu':'Main Menu',
    'newgame':'New Game', 'full screen':'Fullscreen', 'windowed':'Window',
}
_SETTING_HEADINGS = frozenset(('Display', 'Text Speed', 'Auto-Forward Time',
    'Music Volume', 'Sound Volume', 'Voice Volume', 'Rollback Side', 'Language'))
_NAVIGATION_SYMBOLS = frozenset(('<', '>', '<<', '>>', '←', '→', '‹', '›', '«', '»'))

def _canonical_caption(caption):
    folded = caption.strip().casefold()
    for label in LABELS:
        if label.casefold() == folded:
            return label
    return _ALIASES.get(folded)


def fixed_ui_translation(source, target_lang, purpose, template=None, context_key='', disambiguation=''):
    settings_heading = (purpose == 'other_ui' and
                        context_key.split('/', 1)[0] == 'preferences')
    if purpose != 'button_label' and not settings_heading:
        return None
    target = official_target_language(target_lang)
    if target is None:
        return None
    # Preserve formatting wrappers; disambiguation is never displayed.
    hints = disambiguation or '|'.join(re.findall(r'\{#([^{}]*)\}', source))
    source = re.sub(r'\{#[^{}]*\}', '', source)
    match = re.fullmatch(r'(\s*(?:\{[^{}]+\})*)([^{}]*?)((?:\{[^{}]+\})*\s*)', source)
    if not match:
        return None
    prefix, caption, suffix = match.groups()
    if not caption.strip():
        return None
    if purpose == 'button_label' and (caption.strip() in _NAVIGATION_SYMBOLS or
                                    re.fullmatch(r'[0-9]+', caption.strip())):
        return prefix + caption + suffix
    # Ren'Py save-page abbreviations are not auto-forward / skip controls.
    page = {'auto_page':('a','Auto'), 'quick_page':('q','Quick Save')}.get(hints)
    canonical = page[1] if page and caption.strip().casefold() == page[0] else _canonical_caption(caption)
    if canonical is None:
        candidates = {key for table in TRANSLATIONS.values()
                      for key, value in table.items()
                      if value.casefold() == caption.strip().casefold()}
        if len(candidates) == 1:
            canonical = candidates.pop()
    if canonical is None and isinstance(template, str) and not re.search(r'\[|⟦RL_|%', template):
        # Original labels may survive as templates after official localization.
        plain = re.sub(r'\{#[^{}]*\}', '', template)
        plain = re.sub(r'\{/?(?:b|i|u|s|color|alpha|font|size)(?:=[^{}]*)?\}', '', plain)
        canonical = _canonical_caption(plain)
    if canonical is None or (settings_heading and canonical not in _SETTING_HEADINGS):
        return None
    return prefix + TRANSLATIONS[target][canonical] + suffix


def startup_labels(target_lang):
    """Precompute the same standard rules for an exact engine caption."""
    return {purpose: dict(table) for purpose, table in _startup_labels(official_target_language(target_lang)).items()}


@lru_cache(maxsize=len(TRANSLATIONS) + 1)
def _startup_labels(target_lang):
    captions=set(LABELS).union(_ALIASES)
    for language in TRANSLATIONS.values():
        captions.update(language.values())
    return {purpose:{caption.lower():value for caption in sorted(captions)
            if (value:=fixed_ui_translation(caption,target_lang,purpose,context_key=context))}
            for purpose,context in (('button_label',''),('other_ui','preferences/other_ui'))}

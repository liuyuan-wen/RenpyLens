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
    'auto forward time':'Auto-Forward Time', 'quicksave':'Quick Save', 'quickload':'Quick Load', 'mainmenu':'Main Menu',
    'q.save':'Quick Save', 'q.load':'Quick Load', 'prefs':'Preferences',
    'log':'History', 'settings':'Preferences', 'options':'Preferences', 'load game':'Load',
    'save game':'Save', 'quit game':'Quit', 'exit':'Quit', 'menu':'Main Menu',
    'newgame':'New Game', 'full screen':'Fullscreen', 'windowed':'Window',
}
_SETTING_HEADINGS = frozenset(('Preferences', 'Display', 'Text Speed', 'Auto-Forward Time',
    'Music Volume', 'Sound Volume', 'Voice Volume', 'Rollback Side', 'Language', 'Skip',
    'After Choices', 'Music', 'Sound', 'Volume'))
# Short choices like "All" or "Stop" are ambiguous outside preferences.
_PREFERENCE_WORDS = ('Seen', 'All', 'Stop', 'Volume', 'Music', 'Sound')
_PREFERENCE_ROWS = (
    '已读|全部|停止|音量|音乐|音效', '已讀|全部|停止|音量|音樂|音效',
    'Seen|All|Stop|Volume|Music|Sound', '既読|すべて|停止|音量|音楽|効果音',
    '읽은 내용|모두|정지|음량|음악|효과음', 'Déjà lu|Tout|Arrêter|Volume|Musique|Sons',
    'Gelesen|Alles|Anhalten|Lautstärke|Musik|Ton', 'Leído|Todo|Detener|Volumen|Música|Sonido',
    'Lido|Tudo|Parar|Volume|Música|Som', 'Прочитанное|Всё|Стоп|Громкость|Музыка|Звук',
    'Già letto|Tutto|Ferma|Volume|Musica|Suono', 'อ่านแล้ว|ทั้งหมด|หยุด|ระดับเสียง|เพลง|เสียง',
    'Đã đọc|Tất cả|Dừng|Âm lượng|Nhạc|Âm thanh', 'Sudah dibaca|Semua|Berhenti|Volume|Musik|Suara',
    'المقروء|الكل|إيقاف|مستوى الصوت|الموسيقى|الصوت', 'Okunan|Tümü|Dur|Ses düzeyi|Müzik|Ses',
    'Przeczytane|Wszystko|Zatrzymaj|Głośność|Muzyka|Dźwięk', 'Прочитане|Усе|Зупинити|Гучність|Музика|Звук',
    'Přečtené|Vše|Zastavit|Hlasitost|Hudba|Zvuk', 'Olvasott|Mind|Leállítás|Hangerő|Zene|Hang',
    'Gelezen|Alles|Stoppen|Volume|Muziek|Geluid', 'Läst|Allt|Stoppa|Volym|Musik|Ljud',
)
_PREFERENCES = {lang: dict(zip(_PREFERENCE_WORDS, row.split('|'), strict=True))
                for lang, row in zip(_ROWS, _PREFERENCE_ROWS, strict=True)}
_PREFERENCE_KEYS = {word.casefold():word for word in _PREFERENCE_WORDS}
_SCREEN_HEADINGS = {'preferences': _SETTING_HEADINGS, 'save': frozenset(('Save',)), 'load': frozenset(('Load',))}
# Ren'Py 8.5 common.rpy and screens.rpy, with missing translations supplied locally.
_STANDARD_ROWS = {
    '简体中文': (
        '您确定吗？',
        '您确定要删除此存档吗？',
        '您确定要覆盖此存档吗？',
        '读取存档将会使未保存的进度丢失。\n您确定要继续吗？',
        '您确定要退出吗？',
        '您确定要返回到标题界面吗？\n此操作将会使未保存的进度丢失。',
        '您确定要从上次中断的地方继续吗？',
        '您确定要结束回想吗？',
        '您确定要开始快进吗？',
        '您确定要直接快进到下个选项吗？',
        '您确定要跳过未读对话，直接快进到下个选项吗？',
        '第 {n} 页|自动存档|快速存档|空存档位|键盘|鼠标|手柄|制作人员|其他|操作说明|语音|音乐|音效',
    ),
    '繁體中文': (
        '是否確認？',
        '您確定您要刪掉這份存檔嗎？',
        '您確定您要覆寫您的存檔？',
        '載入將會失去所有未儲存的進度。\n您確定您要這麼做嗎？',
        '您確定您要離開嗎？',
        '您確定您想回到標題畫面嗎？\n這將使您失去所有未儲存的進度。',
        '您確定要從上次中斷的地方繼續嗎？',
        '你確認你想要結束回想嗎？',
        '是否確定開始略過？',
        '是否確定跳到下一個選項？',
        '你確認你想要跳過沒看過的對話直接跳到下一個選項嗎？',
        '頁面 {n}|自動儲存|快速儲存|空槽|鍵盤|滑鼠|遊戲手柄|製作人員|其他|操作說明|語音|音樂|音效',
    ),
    'English': (
        'Are you sure?',
        'Are you sure you want to delete this save?',
        'Are you sure you want to overwrite your save?',
        'Loading will lose unsaved progress.\nAre you sure you want to do this?',
        'Are you sure you want to quit?',
        'Are you sure you want to return to the main menu?\nThis will lose unsaved progress.',
        'Are you sure you want to continue where you left off?',
        'Are you sure you want to end the replay?',
        'Are you sure you want to begin skipping?',
        'Are you sure you want to skip to the next choice?',
        'Are you sure you want to skip unseen dialogue to the next choice?',
        'Page {n}|Auto saves|Quick saves|Empty Slot|Keyboard|Mouse|Gamepad|Credits|Other|Controls|Voice|Music|Sound',
    ),
    '日本語': (
        '続けますか？',
        'このセーブデータを消去しますか？',
        'このセーブデータに上書きしますか？',
        'ロードすると、セーブされていない進行状況は失われます。\nロードしますか？',
        '終了しますか？',
        'メインメニューに戻りますか？\nセーブされていない進行状況は失われます。',
        '続きから開始しますか',
        'リプレイを終了しますか？',
        'スキップを開始しますか？',
        '次の選択肢までスキップしますか？',
        '次の選択肢まで、未読テキストをスキップしますか？',
        'ページ {n}|オートセーブ|クイックセーブ|空のスロット|キーボード|マウス|ゲームパッド|クレジット|その他|操作方法|ボイス|音楽|効果音',
    ),
    '한국어': (
        '정말입니까?',
        '이 세이브 파일을 지우겠습니까?',
        '이 세이브 파일에 덮어쓰겠습니까?',
        '불러오기를 하면 저장하지 않은 데이터를 잃게 됩니다.\n파일을 불러올까요?',
        '종료하겠습니까?',
        '메인 메뉴로 돌아가겠습니까?\n저장하지 않은 데이터는 잃게 됩니다.',
        '이어서 진행하시겠습니까?',
        '리플레이를 종료하겠습니까?',
        '스킵을 시작하겠습니까?',
        '다음 선택지가 나타날 때까지 스킵하겠습니까?',
        '다음 선택지가 나타날 때까지 본 적이 없는 대사까지 모두 스킵하겠습니까?',
        '{n} 페이지|자동 세이브|퀵세이브|빈 슬롯|키보드|마우스|게임패드|제작진|기타|조작법|음성|음악|효과음',
    ),
    'Français': (
        'Êtes-vous sûr\xa0?',
        'Êtes-vous sûr de vouloir supprimer cette sauvegarde\xa0?',
        'Êtes-vous sûr de vouloir écraser cette sauvegarde\xa0?',
        'Le chargement entraînera la perte de votre progression depuis la dernière sauvegarde.\nÊtes-vous sûr de vouloir faire cela\xa0?',
        'Êtes-vous sûr de vouloir quitter\xa0?',
        'Êtes-vous sûr de vouloir retourner au menu principal\xa0?\nVotre progression depuis la dernière sauvegarde sera perdue.',
        'Voulez-vous reprendre là où vous vous êtes arrêté ?',
        'Êtes-vous sûr de vouloir arrêter la rediffusion\xa0?',
        'Êtes-vous sûr de vouloir sauter les dialogues\xa0?',
        'Êtes-vous sûr de vouloir sauter les dialogues jusqu’au prochain choix\xa0?',
        'Êtes-vous sûr de vouloir sauter les dialogues non vus jusqu’au prochain choix\xa0?',
        'Page {n}|Sauvegardes automatiques|Sauvegardes rapides|emplacement vide|Clavier|Souris|Manette|Crédits|Autre|Commandes|Voix|Musique|Sons',
    ),
    'Deutsch': (
        'Bist Du sicher?',
        'Bist Du sicher, dass Du diese Datei löschen möchtest?',
        'Bist Du sicher, dass Du diese Datei überschreiben möchtest?',
        'Beim Laden geht ungespeicherter Fortschritt verloren.\nBist Du sicher, dass Du das tun möchtest?',
        'Bist Du sicher, dass Du das Spiel beenden möchtest?',
        'Bist Du sicher, dass Du zurück zum Hauptmenü möchtest?\nUngespeicherter Fortschritt geht dabei verloren.',
        'Möchtest du dort weitermachen, wo du aufgehört hast?',
        'Bist Du sicher, dass Du die Szenen-Wiederholung beenden möchtest?',
        'Bist Du sicher, dass Du vorspulen möchtest?',
        'Bist Du sicher, dass Du zur nächsten Entscheidung springen möchtest?',
        'Bist Du sicher, dass Du ungesehenen Dialog bis zur nächsten Entscheidung überspringen möchtest?',
        'Seite {n}|Automatische Speicherstände|Schnellspeicherstände|leerer Speicherplatz|Tastatur|Maus|Gamepad|Mitwirkende|Sonstiges|Steuerung|Stimme|Musik|Ton',
    ),
    'Español': (
        '¿Seguro?',
        '¿Seguro que quieres borrar esta partida?',
        '¿Seguro que quieres sobreescribir esta partida?',
        'Al cargar se perderá el progreso no guardado.\n¿Seguro que quieres hacer esto?',
        '¿Seguro que quieres salir?',
        '¿Seguro que quieres volver al menú principal?\nSe perderá el progreso no guardado.',
        '¿Seguro que quieres continuar donde lo dejaste?',
        '¿Seguro que quieres finalizar la repetición?',
        '¿Seguro que quieres empezar el modo salto de escenas?',
        '¿Seguro que quieres saltar hasta la próxima elección?',
        '¿Seguro que quieres saltar el texto no visto hasta la próxima elección?',
        'Página {n}|Grabación automática|Grabación rápida|vacío|Teclado|Ratón|Mando|Créditos|Otros|Controles|Voz|Música|Sonido',
    ),
    'Português': (
        'Tem certeza?',
        'Certeza que deseja deletar este jogo salvo?',
        'Certeza que deseja substituir o jogo salvo?',
        'Carregando, perderá o jogo não salvo. \nCerteza que deseja fazer isso?',
        'Certeza que deseja sair ?',
        'Certeza que deseja voltar para o menu principal?\nPerderá todo jogo não salvo.',
        'Deseja continuar de onde parou?',
        'Deseja encerrar a repetição?',
        'Certeza que deseja começar a pular os dialogos?',
        'Certeza que deseja pular para a próxima escolha?',
        'Deseja pular os diálogos não lidos até a próxima escolha?',
        'Página {n}|Salvamentos automáticos|Salvamentos rápidos|Espaço vazio|Teclado|Mouse|Controle|Créditos|Outros|Controles|Voz|Música|Som',
    ),
    'Русский': (
        'Вы уверены?',
        'Вы уверены, что хотите удалить это сохранение?',
        'Вы уверены, что хотите перезаписать ваше сохранение?',
        'Загрузка игры приведёт к потере несохранённого прогресса.\nВы уверены, что хотите это сделать?',
        'Вы уверены, что хотите выйти?',
        'Вы уверены, что хотите вернуться в главное меню?\nЭто приведёт к потере несохранённого прогресса.',
        'Вы уверены, что хотите продолжить с того места, на котором остановились?',
        'Вы уверены, что хотите завершить повтор?',
        'Вы уверены, что хотите начать пропуск?',
        'Вы точно хотите пропустить всё до следующего выбора?',
        'Вы уверены, что хотите пропустить непрочитанные диалоги до следующего выбора?',
        '{n} страница|Автосохранения|Быстрые сохранения|Пустой слот|Клавиатура|Мышь|Геймпад|Авторы|Прочее|Управление|Голос|Музыка|Звук',
    ),
    'Italiano': (
        'Confermi?',
        'Confermi di voler cancellare questo salvataggio?',
        'Confermi di voler sovrascrivere questo salvataggio?',
        'Caricare causerà la perdita di progressi non salvati.\nConfermi?',
        'Confermi di voler uscire?',
        'Confermi di voler tornare al menu principale?\nQuesto causerà la perdita di progressi non salvati.',
        'Vuoi riprendere da dove avevi interrotto?',
        'Confermi di voler terminare il replay?',
        'Confermi di voler iniziare a saltare?',
        'Confermi di voler saltare alla prossima scelta?',
        'Confermi di voler saltare il testo non letto fino alla prossima scelta?',
        'Pagina {n}|Salvataggi automatici|Salvataggi rapidi|Spazio Vuoto|Tastiera|Mouse|Gamepad|Riconoscimenti|Altro|Comandi|Voce|Musica|Suono',
    ),
    'ไทย': (
        'แน่ใจหรือไม่?',
        'แน่ใจหรือไม่ว่าต้องการลบไฟล์บันทึกนี้?',
        'แน่ใจหรือไม่ว่าต้องการเขียนทับไฟล์บันทึกของคุณ?',
        'การโหลดจะทำให้ความคืบหน้าที่ยังไม่ได้บันทึกสูญหาย\nต้องการดำเนินการต่อหรือไม่?',
        'แน่ใจหรือไม่ว่าต้องการออกจากเกม?',
        'แน่ใจหรือไม่ว่าต้องการกลับไปที่เมนูหลัก?\nความคืบหน้าที่ยังไม่ได้บันทึกจะสูญหาย',
        'ต้องการเล่นต่อจากจุดที่ค้างไว้หรือไม่?',
        'ต้องการจบการเล่นซ้ำหรือไม่?',
        'ต้องการเริ่มข้ามหรือไม่?',
        'ต้องการข้ามไปยังตัวเลือกถัดไปหรือไม่?',
        'ต้องการข้ามบทสนทนาที่ยังไม่ได้อ่านไปยังตัวเลือกถัดไปหรือไม่?',
        'หน้า {n}|บันทึกอัตโนมัติ|บันทึกด่วน|ช่องว่าง|แป้นพิมพ์|เมาส์|เกมแพด|เครดิต|อื่น ๆ|การควบคุม|เสียงพากย์|เพลง|เสียง',
    ),
    'Tiếng Việt': (
        'Bạn có chắc chắn?',
        'Bạn có chắc chắn muốn xóa file lưu này?',
        'Bạn có chắc muốn ghi đè file lưu này?',
        'Tải file load sẽ làm mất tiến trình chưa được lưu này. \nBạn có chắc muốn làm điều này?',
        'Bạn có chắc chắn bạn muốn thoát ra?',
        'Bạn có chắc chắn bạn muốn quay trở lại menu chính? \n Nó sẽ làm mất tiến trình chưa được lưu này.',
        'Bạn có chắc muốn tiếp tục từ nơi đã dừng lại không?',
        'Are you sure you want to end the replay?',
        'Bạn có chắc chắn muốn lướt bỏ qua không?',
        'Bạn có chắc chắn muốn lướt bỏ qua tới lựa chọn tiếp theo không?',
        'Are you sure you want to skip unseen dialogue to the next choice?',
        'Page {n}|Automatic saves|Quick saves|empty slot|Keyboard|Mouse|Tay cầm|Danh đề|Khác|Điều khiển|Giọng nói|Nhạc|Âm thanh',
    ),
    'Bahasa Indonesia': (
        'Apakah kamu yakin?',
        'Apakah kamu yakin ingin menghapus save ini?',
        'Apakah kamu yakin ingin menimpa save ini?',
        'Loading akan menghapus proses yang belum tersimpan.\nApakah kamu yakin?',
        'Apakah kamu yakin ingin keluar?',
        'Apakah kamu yakin ingin kembali ke main menu?\nProgress belum tersimpan akan hilang.',
        'Yakin ingin melanjutkan dari posisi terakhir?',
        'Apakah kamu yakin untuk mengakhiri replay?',
        'Apakah kamu yakin akan memulai skipping?',
        'Apakah kamu yakin ingin meloncat ke pilihan berikutnya?',
        'Apakah kamu yakin ingin meloncati dialog yang belum terlihat sampai ke pilihan berikutnya?',
        'Halaman {n}|Otomatis save|Save cepat|Slot Kosong|Papanketik|Tetikus|Gamepad|Kredit|Lainnya|Kontrol|Suara|Musik|Suara',
    ),
    'العربية': (
        'هل انت متأكد؟',
        'هل انت متأكد من رغبتك في حذف خانة الحفظ هذه؟',
        'هل انت متأكد من رغبتك في الحفظ على هذه الخانة؟',
        'الاسترجاع سيضيع كل ما فعلته منذ خانة الحفظ السابقة. \n هل انت متأكد من رغبتك في الاسترجاع إلى هذه النقطة؟',
        'هل انت متأكد من رغبتك في الخروج؟',
        'هل انت متأكد من رغبتك في العودة للقائمة الرئيسية؟ \n كل ما لم تقم بحفظة سيضيع.',
        'هل تريد بالتأكيد المتابعة من حيث توقفت؟',
        'هل أنت متأكد من رغبتك في الخروج من الإعادة؟',
        'هل أنت متأكد من رغبتك في البدء بالتسريع؟',
        'هل انت متأكد من رغبتك في التسريع حتى الخيار التالي؟',
        'هل أنت متأكد من رغبتك في تسريع كل الحوارات حتى التي لم تسبق رؤيتها؟',
        'صفحة {n}|الحفظ التلقائي|الحفظ السريع|خانة فارغة|لوحة المفاتيح|الفأرة|عصا اللعب|فريق العمل|أخرى|عناصر التحكم|الصوت|الموسيقى|الصوت',
    ),
    'Türkçe': (
        'Emin misiniz?',
        'Bu kaydı silmek istediğinize emin misiniz?',
        'Bu kaydın üstüne yazmak istediğinize emin misiniz?',
        'Yüklemek kaydedilmemiş ilerlemenizin kaybolmasına sebep olacaktır. \nBunu yapmak istediğinize emin misiniz?',
        'Çıkmak istediğinize emin misiniz?',
        'Ana menüye dönmek istediğinize emin misiniz?\nKaydedilmemiş ilerleme kaybolacaktır.',
        'Kaldığınız yerden devam etmek istediğinize emin misiniz?',
        'Yeniden oynatmayı bitirmek istediğinize emin misiniz?',
        'Atlamaya başlmak istediğinize emin misiniz?',
        'Bir sonraki seçime atlamak istediğinize emin misiniz?',
        'Bir sonraki seçime kadar görülmemiş olan diyalogları atlamak istediğinize emin misiniz?',
        'Sayfa {n}|Otomatik kayıtlar|Hızlı kayıtlar|boş slot|Klavye|Fare|Oyun kumandası|Emeği Geçenler|Diğer|Kontroller|Seslendirme|Müzik|Ses',
    ),
    'Polski': (
        'Czy na pewno?',
        'Czy na pewno chcesz usunąć ten zapis?',
        'Czy na pewno chcesz nadpisać twój zapis?',
        'Wczytywanie spowoduje utratę niezapisanego progresu.\nCzy na pewno chcesz to zrobić?',
        'Czy na pewno chcesz wyjść?',
        'Czy na pewno chcesz wrócić do menu głównego?\nSpowoduje to utratę niezapisanych postępów.',
        'Czy na pewno chcesz kontynuować od miejsca, w którym przerwano grę?',
        'Czy na pewno chcesz zakończyć powtórkę?',
        'Czy na pewno chcesz zacząć pomijać?',
        'Czy na pewno chcesz pominąć do następnego wyboru?',
        'Czy na pewno chcesz pominąć nie spotkane dialogi do następnego wyboru?',
        'Strona {n}|Automatyczny zapis|Szybki zapis|Puste miejsce|Klawiatura|Mysz|Gamepad|Twórcy|Inne|Sterowanie|Głos|Muzyka|Dźwięk',
    ),
    'Українська': (
        'Ви впевнені?',
        'Ви дійсно бажаєте видалити дане збереження?',
        'Ви дійсно бажаєте перезаписати збереження?',
        'Завантаження призведе до втрати незбереженого поступу.\nВи дійсно бажаєте продовжити?',
        'Ви дійсно бажаєте вийти?',
        'Ви дійсно бажаєте повернутися до головного меню?\nЦя дія призведе до втрати незбереженого поступу.',
        'Ви дійсно бажаєте продовжити з того місця, на якому зупинилися?',
        'Ви дійсно бажаєте закінчити повтор?',
        'Ви дійсно бажаєте почати пропускати?',
        'Ви дійсно бажаєте пропускати до наступного вибору?',
        'Ви дійсно бажаєте пропустити непрочитані діалоги до наступного вибору?',
        'Сторінка {n}|Автоматичні збереження|Швидкі збереження|порожня комірка|Клавіатура|Миша|Ґеймпад|Автори|Інше|Керування|Голос|Музика|Звук',
    ),
    'Čeština': (
        'Opravdu?',
        'Opravdu chcete smazat tuto uloženou hru?',
        'Opravdu chcete přepsat uloženou hru?',
        'Načtením ztratíte neuložený postup.\nOpravdu chcete pokračovat?',
        'Opravdu chcete ukončit hru?',
        'Opravdu se chcete vrátit do hlavní nabídky?\nNeuložený postup bude ztracen.',
        'Opravdu chcete pokračovat tam, kde jste skončili?',
        'Opravdu chcete ukončit přehrávání?',
        'Opravdu chcete začít přeskakovat?',
        'Opravdu chcete přeskočit k další volbě?',
        'Opravdu chcete přeskočit nepřečtené dialogy až k další volbě?',
        'Strana {n}|Automatické pozice|Rychlé pozice|Prázdná pozice|Klávesnice|Myš|Gamepad|Autoři|Ostatní|Ovládání|Hlas|Hudba|Zvuk',
    ),
    'Magyar': (
        'Biztos vagy benne?',
        'Biztosan törlöd ezt a mentést?',
        'Biztosan felülírod a mentést?',
        'Betöltéskor a nem mentett haladás elvész.\nBiztosan folytatod?',
        'Biztosan kilépsz?',
        'Biztosan visszatérsz a főmenübe?\nA nem mentett haladás elvész.',
        'Biztosan ott folytatod, ahol abbahagytad?',
        'Biztosan befejezed a visszajátszást?',
        'Biztosan elkezded az átugrást?',
        'Biztosan a következő választásig ugrasz?',
        'Biztosan átugrod az olvasatlan párbeszédeket a következő választásig?',
        '{n}. oldal|Automatikus mentések|Gyorsmentések|Üres hely|Billentyűzet|Egér|Kontroller|Stáblista|Egyéb|Irányítás|Beszéd|Zene|Hang',
    ),
    'Nederlands': (
        'Weet je het zeker?',
        'Weet je zeker dat je dit opgeslagen spel wilt verwijderen?',
        'Weet je zeker dat je dit opgeslagen spel wilt overschrijven?',
        'Bij het laden gaat niet-opgeslagen voortgang verloren.\nWeet je zeker dat je wilt doorgaan?',
        'Weet je zeker dat je wilt afsluiten?',
        'Weet je zeker dat je terug wilt naar het hoofdmenu?\nNiet-opgeslagen voortgang gaat verloren.',
        'Wil je verdergaan waar je gebleven was?',
        'Weet je zeker dat je de herhaling wilt beëindigen?',
        'Wil je beginnen met overslaan?',
        'Wil je overslaan tot de volgende keuze?',
        'Wil je ongelezen dialogen overslaan tot de volgende keuze?',
        'Pagina {n}|Automatische opslag|Snelle opslag|Lege plek|Toetsenbord|Muis|Gamepad|Aftiteling|Overig|Besturing|Stem|Muziek|Geluid',
    ),
    'Svenska': (
        'Är du säker?',
        'Vill du verkligen ta bort den här sparfilen?',
        'Vill du verkligen skriva över din sparfil?',
        'Om du laddar förlorar du allt som inte har sparats.\nVill du fortsätta?',
        'Vill du verkligen avsluta?',
        'Vill du verkligen återgå till huvudmenyn?\nAllt som inte har sparats går förlorat.',
        'Vill du fortsätta där du slutade?',
        'Vill du verkligen avsluta reprisen?',
        'Vill du börja hoppa över text?',
        'Vill du hoppa till nästa val?',
        'Vill du hoppa över oläst dialog fram till nästa val?',
        'Sida {n}|Automatiska sparningar|Snabbsparningar|Tom plats|Tangentbord|Mus|Handkontroll|Medverkande|Övrigt|Kontroller|Röst|Musik|Ljud',
    ),
}

_QUESTIONS = _STANDARD_ROWS['English'][:-1]
_MESSAGES = {lang: dict(zip(_QUESTIONS, row[:-1], strict=True)) for lang, row in _STANDARD_ROWS.items()}
_EXTRA_LABELS = tuple(_STANDARD_ROWS['English'][-1].split('|'))
LABELS += _EXTRA_LABELS
for _language, _table in TRANSLATIONS.items():
    _table.update(zip(_EXTRA_LABELS, _STANDARD_ROWS[_language][-1].split('|'), strict=True))
_CANONICAL = {label.casefold(): label for label in LABELS}
_ALIASES.update({'automatic saves': 'Auto saves', 'empty slot.': 'Empty Slot'})
_NAVIGATION = frozenset(('Preferences', 'Music', 'Credits', 'Help', 'Language', 'Other',
                         'Main Menu', 'Controls', 'Keyboard', 'Mouse', 'Gamepad', 'Voice', 'Sound'))
_SLOTS = frozenset(('Page {n}', 'Auto saves', 'Quick saves', 'Empty Slot'))
_SCREEN_HEADINGS.update({screen: _NAVIGATION for screen in
                         ('navigation', 'game_menu', 'main_menu', 'help', 'credits', 'settings')})
for _screen in ('save', 'load', 'file_slots'):
    _SCREEN_HEADINGS[_screen] = _SCREEN_HEADINGS.get(_screen, frozenset()) | _SLOTS | _NAVIGATION
_SCREEN_HEADINGS['preferences'] |= _NAVIGATION
_NAVIGATION_SYMBOLS = frozenset(('<', '>', '<<', '>>', '←', '→', '‹', '›', '«', '»'))

def _canonical_caption(caption):
    folded = caption.strip().casefold()
    return _CANONICAL.get(folded) or _ALIASES.get(folded)


def fixed_ui_translation(source, target_lang, purpose, template=None, context_key='', disambiguation=''):
    target = official_target_language(target_lang)
    if purpose=='message' and context_key.split('/',1)[0] in ('confirm','yesno_prompt'):
        return _MESSAGES.get(target, {}).get(source.strip())
    headings = _SCREEN_HEADINGS.get(context_key.split('/', 1)[0]) if purpose == 'other_ui' else None
    if purpose != 'button_label' and not headings:
        return None
    if target is None:
        return None
    if not headings or 'Page {n}' in headings:
        page = re.fullmatch(r'Page ([0-9]+|\{n\}|\{\})', source.strip(), re.IGNORECASE)
        if page:
            return TRANSLATIONS[target]['Page {n}'].replace('{n}', page[1])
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
    if context_key.split('/', 1)[0] == 'preferences' and not hints:
        word = _PREFERENCE_KEYS.get(caption.strip().casefold())
        if word and (purpose == 'button_label' or word in headings):
            return prefix + _PREFERENCES[target][word] + suffix
    # Ren'Py save-page abbreviations are not auto-forward / skip controls.
    page = {'auto_page':('a','Auto'), 'quick_page':('q','Quick Save')}.get(hints)
    canonical = page[1] if page and caption.strip().casefold() == page[0] else _canonical_caption(caption)
    if canonical is None:
        candidates = {key for table in TRANSLATIONS.values()
                      for key, value in table.items()
                      if value.casefold() == caption.strip().casefold()}
        if len(candidates) == 1:
            canonical = next(iter(candidates))
    if canonical is None and isinstance(template, str) and not re.search(r'\[|⟦RL_|%', template):
        # Original labels may survive as templates after official localization.
        plain = re.sub(r'\{#[^{}]*\}', '', template)
        plain = re.sub(r'\{/?(?:b|i|u|s|color|alpha|font|size)(?:=[^{}]*)?\}', '', plain)
        canonical = _canonical_caption(plain)
    if canonical is None or (headings and canonical not in headings):
        return None
    return prefix + TRANSLATIONS[target][canonical] + suffix


def startup_labels(target_lang):
    """Precompute the same standard rules for an exact engine caption."""
    return {purpose: dict(table) for purpose, table in _startup_labels(official_target_language(target_lang)).items()}


@lru_cache(maxsize=len(TRANSLATIONS) + 1)
def _startup_labels(target_lang):
    captions=set(LABELS).union(_ALIASES, _PREFERENCE_WORDS)
    localized = {}
    for language in TRANSLATIONS.values():
        for key, value in language.items():
            localized.setdefault(value.casefold(), set()).add(key)
    contexts = [('button_label', 'button_label', ''), ('other_ui', 'other_ui', 'preferences/other_ui'),
                ('preferences/button_label', 'button_label', 'preferences/button_label')]
    contexts.extend((screen+'/other_ui', 'other_ui', screen+'/other_ui') for screen in _SCREEN_HEADINGS
                    if screen != 'preferences')
    labels = {}
    tables = {}
    for key, purpose, context in contexts:
        group = _SCREEN_HEADINGS.get(context.split('/')[0]) if purpose == 'other_ui' else key
        if group not in tables:
            tables[group] = {caption.lower(): value for caption in sorted(captions)
                             if (value := fixed_ui_translation(caption, target_lang, purpose, context_key=context))}
            table = tables[group]
            for caption, candidates in localized.items():
                if caption not in table and len(candidates) == 1:
                    canonical = next(iter(candidates)).lower()
                    if canonical in table:
                        table[caption] = table[canonical]
        labels[key] = tables[group]
    labels['message']={source.lower(): value for source, value in _MESSAGES.get(target_lang, {}).items()}
    for hint, caption in (('auto_page', 'A'), ('quick_page', 'Q')):
        value = fixed_ui_translation(caption, target_lang, 'button_label', disambiguation=hint)
        if value:
            labels['button_label/'+hint] = {caption.lower(): value}
    return labels

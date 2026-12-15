/* RPGM tools: external plugin game entry. MV and MZ, ES5 syntax. */
exports.activate = function(context) {
    "use strict";
    var gameToolsUI = context.theme;


    var qolEnabled = false, qolLocale = "en_US", qolFeatures = {}, shortcuts = {};
    var hideName = false, hideDialogue = false, refreshQoL = null;
    var dialogueRollbackCheckpoint = null, dialogueRollbackRestoring = false;
    var toolsContext = null, actions = {};
    function dialogueRollbackEnabled() {
        return qolEnabled && qolFeatures.dialogueRollback === true;
    }
    function captureDialogueRollbackCheckpoint(event) {
        if (!dialogueRollbackEnabled() || dialogueRollbackRestoring ||
                dialogueRollbackCheckpoint || !event ||
                Number(event._trigger) !== 0 || event._starting ||
                typeof DataManager === "undefined" || !DataManager ||
                typeof DataManager.makeSaveContents !== "function" ||
                typeof JsonEx === "undefined" || !JsonEx ||
                typeof JsonEx.stringify !== "function") {
            return;
        }
        var list = typeof event.list === "function" ? event.list() : null;
        if (!list || list.length <= 1) return;
        try {
            var mapId = typeof $gameMap !== "undefined" && $gameMap &&
                typeof $gameMap.mapId === "function" ? Number($gameMap.mapId()) : 0;
            dialogueRollbackCheckpoint = {
                snapshot: JsonEx.stringify(DataManager.makeSaveContents()),
                mapId: mapId,
                eventId: Number(event._eventId || 0),
                bgm: typeof AudioManager !== "undefined" && AudioManager &&
                    typeof AudioManager.saveBgm === "function" ? AudioManager.saveBgm() : null,
                bgs: typeof AudioManager !== "undefined" && AudioManager &&
                    typeof AudioManager.saveBgs === "function" ? AudioManager.saveBgs() : null
            };
        } catch (error) {
            dialogueRollbackCheckpoint = null;
        }
    }
    function clearDialogueRollbackCheckpoint(interpreter) {
        var checkpoint = dialogueRollbackCheckpoint;
        if (!checkpoint || !interpreter || typeof $gameMap === "undefined" || !$gameMap ||
                interpreter !== $gameMap._interpreter) {
            return;
        }
        if (Number(interpreter._mapId || 0) === checkpoint.mapId &&
                Number(interpreter._eventId || 0) === checkpoint.eventId) {
            dialogueRollbackCheckpoint = null;
        }
    }
    function shortcutMatches(event, value) {
        var shortcut = String(value || "").trim();
        if (!shortcut) return false;
        var plusKey = /\+\+$/.test(shortcut);
        var parts = plusKey ? shortcut.substring(0, shortcut.length - 2).split("+") : shortcut.split("+");
        var key = plusKey ? "+" : String(parts.pop() || "").trim().toUpperCase();
        var ctrl = false, alt = false, shift = false, meta = false;
        parts.forEach(function(part) {
            part = String(part || "").trim().toUpperCase();
            if (part === "CTRL" || part === "CONTROL") ctrl = true;
            else if (part === "ALT") alt = true;
            else if (part === "SHIFT") shift = true;
            else if (part === "META") meta = true;
        });
        var keyCode = key.length === 1 ? key.charCodeAt(0) : ({
            SPACE:32, TAB:9, ESC:27, ESCAPE:27, ENTER:13, RETURN:13,
            BACKSPACE:8, DELETE:46, DEL:46, INSERT:45, INS:45, HOME:36, END:35,
            PAGEUP:33, PGUP:33, PAGEDOWN:34, PGDOWN:34, LEFT:37, UP:38, RIGHT:39, DOWN:40,
            "+":187, "=":187, "-":189, ",":188, ".":190, "/":191,
            ";":186, "[":219, "\\":220, "]":221, "'":222
        })[key];
        if (/^F([1-9]|1[0-9]|2[0-4])$/.test(key)) keyCode = 111 + Number(key.substring(1));
        return Number(event.keyCode) === keyCode && !!event.ctrlKey === ctrl &&
            !!event.altKey === alt && !!event.shiftKey === shift && !!event.metaKey === meta;
    }
    function setupQoL() {
        var visibility = require("./text_visibility").create(toolsContext);
        var dictionaries = {
            zh_CN: {
                gallery: "临时解锁画廊", galleryExit: "退出回想并恢复", galleryLoading: "正在查找回想室…", galleryEntered: "已进入临时回想；退出恢复原进度，不保留收录", galleryBusy: "请在地图自由行动时进入回想", galleryUnsupported: "未识别到唯一且具有专用全解锁页的回想室，此游戏暂不支持", galleryFailed: "无法进入临时回想",
                gold: "修改金钱", goldBalance: "余额", goldAmount: "金额", goldIncrease: "增加", goldDecrease: "减少",
                goldInvalid: "请输入正整数", goldUnavailable: "当前无法读取游戏金钱", goldFailed: "修改金钱失败",
                hideName: "隐藏姓名", hideDialogue: "隐藏对白",
                textSpeed: "文字速度", moveSpeed: "高速", normal: "1×", fast: "2×", instant: "即时",
                opacity: "对话框", auto: "自动", rollback: "回退", save: "强制保存",
                speed: "高速", through: "穿墙", encounters: "随机遇敌", victory: "战胜", defeat: "战败",
                on: "开", off: "关", noBattle: "当前不在战斗中",
                winning: "敌人已全部击倒，正在结算胜利", losing: "队伍已被击倒，正在结算战败"
            },
            zh_TW: {
                gallery: "暫時解鎖畫廊", galleryExit: "退出回想並還原", galleryLoading: "正在尋找回想室…", galleryEntered: "已進入暫時回想；退出還原原進度，不保留收錄", galleryBusy: "請在地圖自由行動時進入回想", galleryUnsupported: "未辨識到唯一且具有專用全解鎖頁的回想室，暫不支援此遊戲", galleryFailed: "無法進入暫時回想",
                gold: "修改金錢", goldBalance: "餘額", goldAmount: "金額", goldIncrease: "增加", goldDecrease: "減少",
                goldInvalid: "請輸入正整數", goldUnavailable: "目前無法讀取遊戲金錢", goldFailed: "修改金錢失敗",
                hideName: "隱藏姓名", hideDialogue: "隱藏對白",
                textSpeed: "文字速度", moveSpeed: "高速移動", normal: "1×", fast: "2×", instant: "即時",
                opacity: "對話框", auto: "自動", rollback: "回退", save: "強制儲存",
                speed: "高速", through: "穿牆", encounters: "隨機遇敵", victory: "戰勝", defeat: "戰敗",
                on: "開", off: "關", noBattle: "目前不在戰鬥中",
                winning: "敵人已全部擊倒，正在結算勝利", losing: "隊伍已被擊倒，正在結算戰敗"
            },
            en_US: {
                gallery: "Temporary gallery unlock", galleryExit: "Exit and restore", galleryLoading: "Finding recollection room…", galleryEntered: "Temporary gallery: exiting restores progress, including collection", galleryBusy: "Enter from a freely controllable map", galleryUnsupported: "No unique recollection room with dedicated full-unlock pages found; this game is not supported yet", galleryFailed: "Could not enter temporary gallery",
                gold: "Change money", goldBalance: "Balance", goldAmount: "Amount", goldIncrease: "Add", goldDecrease: "Remove",
                goldInvalid: "Enter a positive whole number", goldUnavailable: "Game currency is unavailable", goldFailed: "Could not change money",
                hideName: "Hide name", hideDialogue: "Hide dialogue",
                textSpeed: "Text speed", moveSpeed: "High speed", normal: "1×", fast: "2×", instant: "Instant",
                opacity: "Dialogue", auto: "Auto", rollback: "Rollback", save: "Force save",
                speed: "Speed", through: "No clip", encounters: "Encounters", victory: "Win", defeat: "Lose",
                on: "On", off: "Off", noBattle: "Not currently in battle",
                winning: "Enemies defeated; resolving victory", losing: "Party defeated; resolving defeat"
            },
            ja_JP: {
                gallery: "ギャラリーを一時解放", galleryExit: "終了して復元", galleryLoading: "回想部屋を検索中…", galleryEntered: "一時回想中：終了時に進行と収集状態を復元します", galleryBusy: "マップで自由行動中に開始してください", galleryUnsupported: "専用の全解放ページを持つ回想部屋を特定できません。このゲームは未対応です", galleryFailed: "一時回想を開始できません",
                gold: "所持金を変更", goldBalance: "所持金", goldAmount: "金額", goldIncrease: "増やす", goldDecrease: "減らす",
                goldInvalid: "正の整数を入力してください", goldUnavailable: "所持金を取得できません", goldFailed: "所持金を変更できませんでした",
                hideName: "名前を隠す", hideDialogue: "台詞を隠す",
                textSpeed: "文字速度", moveSpeed: "高速移動", normal: "1×", fast: "2×", instant: "即時",
                opacity: "会話枠", auto: "自動", rollback: "戻す", save: "強制セーブ",
                speed: "高速", through: "壁抜け", encounters: "ランダム遭遇", victory: "勝利", defeat: "敗北",
                on: "オン", off: "オフ", noBattle: "戦闘中ではありません",
                winning: "敵を倒しました。勝利処理中です", losing: "味方が倒れました。敗北処理中です"
            },
            ko_KR: {
                gallery: "갤러리 임시 해금", galleryExit: "나가서 복원", galleryLoading: "회상 방 찾는 중…", galleryEntered: "임시 회상: 종료 시 수집 상태를 포함한 원래 진행 상황을 복원합니다", galleryBusy: "맵에서 자유롭게 이동할 수 있을 때 시작하세요", galleryUnsupported: "전체 해금 페이지가 있는 고유 회상 방을 찾지 못했습니다. 아직 지원하지 않는 게임입니다", galleryFailed: "임시 회상을 시작할 수 없습니다",
                gold: "소지금 변경", goldBalance: "잔액", goldAmount: "금액", goldIncrease: "추가", goldDecrease: "차감",
                goldInvalid: "양의 정수를 입력하세요", goldUnavailable: "게임 화폐를 읽을 수 없습니다", goldFailed: "소지금을 변경하지 못했습니다",
                hideName: "이름 숨기기", hideDialogue: "대사 숨기기",
                textSpeed: "텍스트 속도", moveSpeed: "고속 이동", normal: "1×", fast: "2×", instant: "즉시",
                opacity: "대화창", auto: "자동", rollback: "되돌리기", save: "강제 저장",
                speed: "고속", through: "벽 통과", encounters: "랜덤 전투", victory: "승리", defeat: "패배",
                on: "켜짐", off: "꺼짐", noBattle: "현재 전투 중이 아닙니다",
                winning: "적을 모두 쓰러뜨렸습니다. 승리를 처리합니다", losing: "파티가 쓰러졌습니다. 패배를 처리합니다"
            },
            ru_RU: {
                gallery: "Временно открыть галерею", galleryExit: "Выйти и восстановить", galleryLoading: "Поиск комнаты воспоминаний…", galleryEntered: "Временная галерея: выход восстановит прогресс и коллекцию", galleryBusy: "Запускайте при свободном перемещении по карте", galleryUnsupported: "Не найдена единственная комната воспоминаний со страницами полного открытия. Игра пока не поддерживается", galleryFailed: "Не удалось открыть временную галерею",
                gold: "Изменить деньги", goldBalance: "Баланс", goldAmount: "Сумма", goldIncrease: "Добавить", goldDecrease: "Убавить",
                goldInvalid: "Введите целое число больше нуля", goldUnavailable: "Валюта игры недоступна", goldFailed: "Не удалось изменить деньги",
                hideName: "Скрыть имя", hideDialogue: "Скрыть реплики",
                textSpeed: "Скорость текста", moveSpeed: "Быстрое движение", normal: "1×", fast: "2×", instant: "Мгновенно",
                opacity: "Диалог", auto: "Авто", rollback: "Откат", save: "Сохранить принудительно",
                speed: "Скорость", through: "Сквозь стены", encounters: "Случайные бои", victory: "Победа", defeat: "Поражение",
                on: "Вкл", off: "Выкл", noBattle: "Сейчас нет боя",
                winning: "Враги побеждены; завершается бой", losing: "Отряд побеждён; завершается поражение"
            }
        };
        var text = dictionaries[qolLocale] || dictionaries.en_US;
        var gallery = featureEnabled("gallery") ? require("./gallery").create(toolsContext, window, text, toast) : null;
        var controls = null;
        var toolbar = null;
        var menuButton = null;
        var menuOpen = false;
        var drag = null;
        var buttons = {};
        var toastTimer = 0;
        var collapseTimer = 0;
        var pointerInside = false;
        var controlPointerDown = false;
        var autoPanelOpen = false;
        var saveSceneOpening = false;

        function featureEnabled(key) {
            return qolEnabled && qolFeatures[key] === true;
        }

        function state() {
            if (typeof $gameSystem === "undefined" || !$gameSystem) return null;
            if (!$gameSystem._rpgMakerQoL) {
                $gameSystem._rpgMakerQoL = {
                    textSpeed: "normal", speed: false, through: false, noEncounters: false,
                    messageOpacity: 100, autoAdvance: false, autoAdvanceSpeed: 50
                };
            }
            var data = $gameSystem._rpgMakerQoL;
            if (typeof data.speed !== "boolean") data.speed = !!data.exploration;
            if (typeof data.through !== "boolean") data.through = !!data.exploration;
            if (typeof data.noEncounters !== "boolean") data.noEncounters = false;
            if (["normal", "fast", "instant"].indexOf(data.textSpeed) < 0) {
                data.textSpeed = "normal";
            }
            if ([100, 70, 40, 0].indexOf(Number(data.messageOpacity)) < 0) {
                data.messageOpacity = 100;
            }
            if (typeof data.autoAdvance !== "boolean") data.autoAdvance = false;
            var autoSpeed = Number(data.autoAdvanceSpeed);
            if (!isFinite(autoSpeed)) autoSpeed = 50;
            data.autoAdvanceSpeed = Math.max(0, Math.min(100, Math.round(autoSpeed)));
            if (Object.prototype.hasOwnProperty.call(data, "exploration")) delete data.exploration;
            return data;
        }

        function ensureToast() {
            if (typeof document === "undefined" || !document.body) return null;
            var element = document.getElementById("renpylens-qol-toast");
            if (!element) {
                element = document.createElement("div");
                element.id = "renpylens-qol-toast";
                element.style.cssText = gameToolsUI.styles.toast;
                toolbar.appendChild(element);
            }
            return element;
        }

        function toast(message) {
            var element = ensureToast();
            if (!element) return;
            element.textContent = message;
            element.style.opacity = "1";
            window.clearTimeout(toastTimer);
            toastTimer = window.setTimeout(function() { element.style.opacity = "0"; }, gameToolsUI.behavior.toast_duration * 1000);
        }

        function refreshControls() {
            visibility.refresh(featureEnabled("textVisibility") && hideName, featureEnabled("textVisibility") && hideDialogue);
            ensureControls();
            if (!controls) return;
            var data = state();
            var scene = typeof SceneManager !== "undefined" ? SceneManager._scene : null;
            var mapScene = typeof Scene_Map !== "undefined" && scene instanceof Scene_Map;
            var title = typeof Scene_Title !== "undefined" && scene instanceof Scene_Title;
            var boot = typeof Scene_Boot !== "undefined" && scene instanceof Scene_Boot;
            var visible = qolEnabled && !!data && !!scene && !title && !boot;
            if (mapScene && dialogueRollbackCheckpoint &&
                    typeof $gameMap !== "undefined" && $gameMap &&
                    typeof $gameMap.mapId === "function" &&
                    Number($gameMap.mapId()) !== dialogueRollbackCheckpoint.mapId) {
                dialogueRollbackCheckpoint = null;
            }
            toolbar.style.display = visible ? "flex" : "none";
            if (!visible) setMenuOpen(false);
            if (buttons.saveAnywhere) {
                buttons.saveAnywhere.textContent = text.save;
                buttons.saveAnywhere.style.display = mapScene ? "block" : "none";
            }
            if (buttons.dialogueRollback) {
                buttons.dialogueRollback.textContent = text.rollback;
                buttons.dialogueRollback.style.display = "block";
                buttons.dialogueRollback.disabled = !mapScene ||
                    !dialogueRollbackCheckpoint || dialogueRollbackRestoring;
                buttons.dialogueRollback.style.opacity = buttons.dialogueRollback.disabled ? ".45" : "1";
            }
            if (!mapScene) saveSceneOpening = false;
            if (!visible) {
                autoPanelOpen = false;
                return;
            }
            paintButton(buttons.hideName, text.hideName, hideName);
            paintButton(buttons.hideDialogue, text.hideDialogue, hideDialogue);
            if (buttons.gallery) buttons.gallery.textContent = gallery.active() ? text.galleryExit : text.gallery;
            if (buttons.gold) buttons.gold.refresh();
            if (buttons.textSpeed) {
                buttons.textSpeed.textContent = text.textSpeed + ": " + text[data.textSpeed];
                buttons.textSpeed.style.background = data.textSpeed === "normal" ?
                    gameToolsUI.colors.button : gameToolsUI.colors.active;
            }
            if (buttons.opacity) {
                buttons.opacity.textContent = text.opacity + ": " + data.messageOpacity + "%";
                buttons.opacity.style.background = data.messageOpacity === 100 ?
                    gameToolsUI.colors.button : gameToolsUI.colors.active;
            }
            if (buttons.autoAdvance) {
                buttons.autoAdvance.button.style.background = data.autoAdvance ?
                    gameToolsUI.colors.active : gameToolsUI.colors.button;
                buttons.autoAdvance.panel.style.display = autoPanelOpen ? "block" : "none";
                buttons.autoAdvance.range.value = String(data.autoAdvanceSpeed);
                buttons.autoAdvance.button.setAttribute(
                    "aria-pressed", data.autoAdvance ? "true" : "false"
                );
                buttons.autoAdvance.range.setAttribute(
                    "aria-valuenow", String(data.autoAdvanceSpeed)
                );
            }
            paintButton(buttons.speed, text.moveSpeed || text.speed, data.speed);
            paintButton(buttons.through, text.through, data.through);
            paintButton(buttons.encounters, text.encounters, !data.noEncounters);
            var inBattle = typeof $gameParty !== "undefined" && $gameParty && $gameParty.inBattle();
            if (buttons.battleOutcome) {
                buttons.battleOutcome.container.style.display = inBattle ? "flex" : "none";
                buttons.battleOutcome.victory.textContent = text.victory;
                buttons.battleOutcome.defeat.textContent = text.defeat;
            }
            positionToolbar();
        }

        function cycleTextSpeed() {
            var data = state();
            if (!data || !featureEnabled("textSpeed")) return;
            data.textSpeed = data.textSpeed === "normal" ? "fast" :
                (data.textSpeed === "fast" ? "instant" : "normal");
            refreshControls();
            toast(text.textSpeed + ": " + text[data.textSpeed]);
        }

        function currentMessageWindow() {
            var scene = typeof SceneManager !== "undefined" ? SceneManager._scene : null;
            if (!scene) return null;
            if (scene._messageWindow) return scene._messageWindow;
            var children = scene._windowLayer && scene._windowLayer.children || [];
            for (var index = 0; index < children.length; index += 1) {
                if (children[index] instanceof Window_Message) return children[index];
            }
            return null;
        }

        function messageHasInteractiveInput(windowObject) {
            try {
                if (windowObject && windowObject.isAnySubWindowActive && windowObject.isAnySubWindowActive()) {
                    return true;
                }
                if (typeof $gameMessage !== "undefined" && $gameMessage) {
                    if ($gameMessage.isChoice && $gameMessage.isChoice()) return true;
                    if ($gameMessage.isNumberInput && $gameMessage.isNumberInput()) return true;
                    if ($gameMessage.isItemChoice && $gameMessage.isItemChoice()) return true;
                }
            } catch (error) {}
            return false;
        }

        function disableAutoAdvance() {
            var data = state();
            if (!data || !featureEnabled("autoAdvance") || !data.autoAdvance) return;
            data.autoAdvance = false;
            autoPanelOpen = false;
            var win = currentMessageWindow();
            if (win) win._renpyLensAutoFrames = null;
            refreshControls();
        }

        function applyMessageOpacity(windowObject) {
            if (!windowObject || !featureEnabled("messageOpacity")) return;
            var data = state();
            if (!data || data.messageOpacity === 100) return;
            var alpha = Math.round(255 * data.messageOpacity / 100);
            if (windowObject._background === 1 && windowObject._dimmerSprite) {
                windowObject._dimmerSprite.opacity = Math.round(
                    Number(windowObject._dimmerSprite.opacity || 255) * data.messageOpacity / 100
                );
            } else if (windowObject._background !== 2) {
                windowObject.opacity = alpha;
            }
        }

        function cycleMessageOpacity() {
            var data = state();
            if (!data || !featureEnabled("messageOpacity")) return;
            var levels = [100, 70, 40, 0];
            var index = levels.indexOf(data.messageOpacity);
            data.messageOpacity = levels[(index + 1) % levels.length];
            var messageWindow = currentMessageWindow();
            if (messageWindow && typeof messageWindow.updateBackground === "function") {
                messageWindow.updateBackground();
            }
            refreshControls();
            toast(text.opacity + ": " + data.messageOpacity + "%");
        }

        function toggleAutoAdvance() {
            var data = state();
            if (!data || !featureEnabled("autoAdvance")) return;
            if (data.autoAdvance && !autoPanelOpen) {
                autoPanelOpen = true;
                refreshControls();
                return;
            }
            data.autoAdvance = !data.autoAdvance;
            autoPanelOpen = data.autoAdvance;
            if (!data.autoAdvance) {
                var win = currentMessageWindow();
                if (win) win._renpyLensAutoFrames = null;
            }
            refreshControls();
            toast(text.auto + ": " + text[data.autoAdvance ? "on" : "off"]);
        }

        function closeAutoPanel() {
            if (!autoPanelOpen) return;
            autoPanelOpen = false;
            refreshControls();
        }

        function openSaveAnywhere() {
            if (!featureEnabled("saveAnywhere") || saveSceneOpening ||
                    typeof SceneManager === "undefined" || !SceneManager ||
                    typeof Scene_Map === "undefined" ||
                    !(SceneManager._scene instanceof Scene_Map) ||
                    typeof Scene_Save === "undefined") {
                return false;
            }
            saveSceneOpening = true;
            closeAutoPanel();
            SceneManager.push(Scene_Save);
            return true;
        }

        function rollbackDialogueInteraction() {
            var checkpoint = dialogueRollbackCheckpoint;
            var currentMapId = typeof $gameMap !== "undefined" && $gameMap &&
                typeof $gameMap.mapId === "function" ? Number($gameMap.mapId()) : 0;
            if (!featureEnabled("dialogueRollback") || !checkpoint ||
                    dialogueRollbackRestoring || checkpoint.mapId !== currentMapId ||
                    typeof DataManager === "undefined" || !DataManager ||
                    typeof DataManager.extractSaveContents !== "function" ||
                    typeof JsonEx === "undefined" || !JsonEx ||
                    typeof JsonEx.parse !== "function" ||
                    typeof SceneManager === "undefined" || !SceneManager ||
                    typeof Scene_Map === "undefined" ||
                    !(SceneManager._scene instanceof Scene_Map) ||
                    typeof SceneManager.goto !== "function") {
                return false;
            }
            dialogueRollbackRestoring = true;
            dialogueRollbackCheckpoint = null;
            closeAutoPanel();
            try {
                DataManager.extractSaveContents(JsonEx.parse(checkpoint.snapshot));
                // Message state is not part of save contents. Stale choices can
                // measure text before the new choice window has its contents sprite.
                $gameMessage.clear();
                if (typeof Input !== "undefined" && Input && typeof Input.clear === "function") {
                    Input.clear();
                }
                if (typeof TouchInput !== "undefined" && TouchInput &&
                        typeof TouchInput.clear === "function") {
                    TouchInput.clear();
                }
                if (typeof AudioManager !== "undefined" && AudioManager) {
                    if (typeof AudioManager.stopMe === "function") AudioManager.stopMe();
                    if (typeof AudioManager.stopSe === "function") AudioManager.stopSe();
                    if (checkpoint.bgm && typeof AudioManager.replayBgm === "function") {
                        AudioManager.replayBgm(checkpoint.bgm);
                    } else if (!checkpoint.bgm && typeof AudioManager.stopBgm === "function") {
                        AudioManager.stopBgm();
                    }
                    if (checkpoint.bgs && typeof AudioManager.replayBgs === "function") {
                        AudioManager.replayBgs(checkpoint.bgs);
                    } else if (!checkpoint.bgs && typeof AudioManager.stopBgs === "function") {
                        AudioManager.stopBgs();
                    }
                }
                SceneManager.goto(Scene_Map);
                dialogueRollbackRestoring = false;
                return true;
            } catch (error) {
                dialogueRollbackCheckpoint = checkpoint;
                dialogueRollbackRestoring = false;
                return false;
            }
        }

        function toggleSpeed() {
            var data = state();
            if (!data || !featureEnabled("moveSpeed")) return;
            data.speed = !data.speed;
            refreshControls();
            toast((text.moveSpeed || text.speed) + ": " + text[data.speed ? "on" : "off"]);
        }

        function toggleThrough() {
            var data = state();
            if (!data || !featureEnabled("through")) return;
            data.through = !data.through;
            refreshControls();
            toast(text.through + ": " + text[data.through ? "on" : "off"]);
        }

        function toggleEncounters() {
            var data = state();
            if (!data || !featureEnabled("encounters")) return;
            data.noEncounters = !data.noEncounters;
            refreshControls();
            toast(text.encounters + ": " + text[data.noEncounters ? "off" : "on"]);
        }

        function winBattle() {
            if (!featureEnabled("battleVictory")) return;
            if (typeof $gameParty === "undefined" || !$gameParty || !$gameParty.inBattle() ||
                    typeof $gameTroop === "undefined" || !$gameTroop) {
                toast(text.noBattle);
                return;
            }
            $gameTroop.members().forEach(function(enemy) {
                if (!enemy || !enemy.isAlive()) return;
                var deathStateId = enemy.deathStateId();
                enemy.setHp(0);
                enemy.addState(deathStateId);
                if (!enemy.isStateAffected(deathStateId)) {
                    enemy._states.push(deathStateId);
                    enemy.refresh();
                }
            });
            // Merely changing battler HP is not enough for several battle
            // systems (notably YEP's action-sequence and CTB/ATB plugins):
            // their normal end check may be suspended until the current
            // sequence finishes. Enter the engine's victory flow explicitly
            // so rewards, callbacks and victory-after-battle plugins still run.
            if (typeof BattleManager !== "undefined" && BattleManager &&
                    typeof BattleManager.processVictory === "function") {
                BattleManager.processVictory();
            }
            toast(text.winning);
        }

        function loseBattle() {
            if (!featureEnabled("battleVictory")) return;
            if (typeof $gameParty === "undefined" || !$gameParty || !$gameParty.inBattle()) {
                toast(text.noBattle);
                return;
            }
            var members = typeof $gameParty.battleMembers === "function" ?
                $gameParty.battleMembers() : $gameParty.members();
            (members || []).forEach(function(actor) {
                if (!actor || (typeof actor.isAlive === "function" && !actor.isAlive())) return;
                var deathStateId = typeof actor.deathStateId === "function" ? actor.deathStateId() : 1;
                if (typeof actor.setHp === "function") actor.setHp(0);
                if (typeof actor.addState === "function") actor.addState(deathStateId);
                if (typeof actor.isStateAffected === "function" &&
                        !actor.isStateAffected(deathStateId) && actor._states) {
                    actor._states.push(deathStateId);
                    if (typeof actor.refresh === "function") actor.refresh();
                }
            });
            if (typeof BattleManager !== "undefined" && BattleManager &&
                    typeof BattleManager.processDefeat === "function") {
                BattleManager.processDefeat();
            }
            toast(text.losing);
        }

        function makeButton(key, handler) {
            var button = document.createElement("button");
            button.type = "button";
            button.style.cssText = gameToolsUI.styles.button;
            button.addEventListener("click", function(event) {
                event.preventDefault();
                event.stopPropagation();
                handler();
            });
            buttons[key] = button;
            controls.appendChild(button);
        }

        function makeAutoControl() {
            var container = document.createElement("div");
            container.style.cssText = [
                "position:relative", "display:block", "min-width:" + gameToolsUI.metrics.panel_min_width + "px", "flex:0 0 auto"
            ].join(";");

            var button = document.createElement("button");
            button.type = "button";
            button.textContent = text.auto;
            button.style.cssText = gameToolsUI.styles.button + ";width:100%;margin:0";
            button.addEventListener("click", function(event) {
                event.preventDefault();
                event.stopPropagation();
                toggleAutoAdvance();
            });

            var panel = document.createElement("div");
            panel.style.cssText = gameToolsUI.styles.sliderPanel;
            var range = document.createElement("input");
            range.type = "range";
            range.min = "0";
            range.max = "100";
            range.step = "5";
            range.value = "50";
            range.setAttribute("aria-label", text.auto);
            range.style.cssText = gameToolsUI.styles.range;
            range.addEventListener("input", function(event) {
                var data = state();
                if (!data) return;
                var value = Number(event && event.target ? event.target.value : range.value);
                data.autoAdvanceSpeed = Math.max(0, Math.min(100, Math.round(value)));
                range.setAttribute("aria-valuenow", String(data.autoAdvanceSpeed));
            });
            range.addEventListener("blur", closeAutoPanel);
            panel.appendChild(range);
            container.appendChild(button);
            container.appendChild(panel);
            buttons.autoAdvance = {
                container: container, button: button, panel: panel, range: range
            };
            controls.appendChild(container);
        }

        function makeSegmentedControl(segments) {
            var container = document.createElement("div");
            container.style.cssText = [
                "height:32px", "display:flex", "align-items:center",
                "border:1px solid rgba(255,255,255,.4)", "border-radius:5px",
                "background:rgba(55,55,60,.86)", "overflow:hidden",
                "box-shadow:none", "box-sizing:border-box"
            ].join(";");

            function makeSegment(key, handler) {
                var button = document.createElement("button");
                button.type = "button";
                button.style.cssText = [
                    "min-width:0", "width:auto", "height:100%", "padding:0 9px", "margin:0",
                    "border:0", "border-radius:0", "background:transparent",
                    "appearance:none", "-webkit-appearance:none", "box-shadow:none",
                    "outline:none", "box-sizing:border-box", "display:block",
                    "white-space:nowrap", "flex:1 1 0",
                    "color:#fff", "font:14px sans-serif", "font-weight:bold",
                    "text-shadow:0 1px 1px #000", "cursor:pointer"
                ].join(";");
                button.addEventListener("click", function(event) {
                    event.preventDefault();
                    event.stopPropagation();
                    handler();
                });
                buttons[key] = button;
                container.appendChild(button);
            }

            segments.forEach(function(segment, index) {
                if (index) {
                    var separator = document.createElement("span");
                    separator.style.cssText = "display:block;width:1px;height:20px;flex:0 0 1px;background:rgba(255,255,255,.28);pointer-events:none";
                    container.appendChild(separator);
                }
                makeSegment(segment[0], segment[1]);
            });
            controls.appendChild(container);
        }

        function makeExplorationControl() {
            var segments = [];
            if (featureEnabled("moveSpeed")) segments.push(["speed", toggleSpeed]);
            if (featureEnabled("through")) segments.push(["through", toggleThrough]);
            makeSegmentedControl(segments);
        }

        function toggleVisibility(field) {
            if (field === "hide_name") hideName = !hideName;
            else hideDialogue = !hideDialogue;
            refreshControls();
            context.emit("tools_visibility", {field:field,value:field === "hide_name" ? hideName : hideDialogue});
        }

        function makeBattleOutcomeControl() {
            var container = document.createElement("div");
            container.style.cssText = [
                "height:32px", "display:none", "align-items:center",
                "border:1px solid rgba(255,255,255,.4)", "border-radius:5px",
                "background:rgba(55,55,60,.9)", "overflow:hidden",
                "box-shadow:none", "box-sizing:border-box"
            ].join(";");

            function makeSegment(label, handler, hoverColor) {
                var button = document.createElement("button");
                button.type = "button";
                button.textContent = label;
                button.style.cssText = [
                    "min-width:0", "width:auto", "height:100%", "padding:0 10px", "margin:0",
                    "border:0", "border-radius:0", "background:transparent",
                    "appearance:none", "-webkit-appearance:none", "box-shadow:none",
                    "outline:none", "box-sizing:border-box", "display:block",
                    "white-space:nowrap", "flex:1 1 0",
                    "color:#fff", "font:14px sans-serif", "font-weight:bold",
                    "text-shadow:0 1px 1px #000", "cursor:pointer"
                ].join(";");
                button.addEventListener("mouseenter", function() {
                    button.style.background = hoverColor;
                });
                button.addEventListener("mouseleave", function() {
                    button.style.background = "transparent";
                });
                button.addEventListener("click", function(event) {
                    event.preventDefault();
                    event.stopPropagation();
                    handler();
                });
                return button;
            }

            var victory = makeSegment(text.victory, winBattle, "rgba(34,139,86,.92)");
            var separator = document.createElement("span");
            separator.style.cssText = [
                "display:block", "width:1px", "height:20px", "flex:0 0 1px",
                "background:rgba(255,255,255,.28)", "pointer-events:none"
            ].join(";");
            var defeat = makeSegment(text.defeat, loseBattle, "rgba(176,62,62,.94)");
            container.appendChild(victory);
            container.appendChild(separator);
            container.appendChild(defeat);
            buttons.battleOutcome = { container: container, victory: victory, defeat: defeat };
            controls.appendChild(container);
        }

        function eventBelongsToControls(event) {
            var target = event && event.target;
            while (target) {
                if (target === controls || target === toolbar) return true;
                target = target.parentNode;
            }
            return false;
        }

        function blockControlPointerEvent(event) {
            var target = event && event.target;
            var nativeInput = target && ["range", "number"].indexOf(String(target.type || "").toLowerCase()) >= 0;
            // Inputs retain native dragging, focus, selection and editing;
            // their events still stop before reaching RPG Maker.
            if (!nativeInput && event && event.type !== "wheel" && typeof event.preventDefault === "function") {
                event.preventDefault();
            }
            if (event && typeof event.stopPropagation === "function") event.stopPropagation();
            if (event && typeof event.stopImmediatePropagation === "function") {
                event.stopImmediatePropagation();
            }
        }

        function guardRpgMakerTouchInput() {
            if (typeof TouchInput === "undefined" || !TouchInput || TouchInput._renpyLensGuarded) return;
            TouchInput._renpyLensGuarded = true;
            ["_onMouseDown", "_onMouseMove", "_onMouseUp", "_onWheel",
             "_onTouchStart", "_onTouchMove", "_onTouchEnd", "_onTouchCancel",
             "_onPointerDown", "_onPointerMove", "_onPointerUp"].forEach(function(name) {
                var original = TouchInput[name];
                if (typeof original !== "function") return;
                TouchInput[name] = function(event) {
                    if (drag || eventBelongsToControls(event)) return;
                    if (name === "_onMouseDown" || name === "_onPointerDown" || name === "_onTouchStart") {
                        if (!event || event.button === undefined || event.button === 0) {
                            if (!messageHasInteractiveInput(currentMessageWindow())) {
                                disableAutoAdvance();
                            }
                        }
                    }
                    return original.apply(this, arguments);
                };
            });
        }

        function positionToolbar() {
            if (!toolbar || !window.innerWidth || toolbar.style.display === "none") return;
            var width = toolbar.offsetWidth;
            var height = toolbar.offsetHeight;
            var left = parseFloat(toolbar.style.left);
            var top = parseFloat(toolbar.style.top);
            if (isNaN(top)) top = 10;
            if (isNaN(left)) left = window.innerWidth - width - 10;
            left = Math.max(0, Math.min(left, window.innerWidth - width));
            top = Math.max(0, Math.min(top, window.innerHeight - height));
            toolbar.style.left = left + "px";
            toolbar.style.top = top + "px";
            if (menuOpen) {
                // Keep the dropdown below its button, moving the toolbar up as needed.
                controls.style.maxHeight = Math.max(0, window.innerHeight - height - 6) + "px";
                top = Math.max(0, Math.min(top, window.innerHeight - height - 6 - controls.offsetHeight));
                toolbar.style.top = top + "px";
                controls.style.left = Math.min(0, window.innerWidth - left - controls.offsetWidth) + "px";
            }
        }

        function cancelCollapse() {
            window.clearTimeout(collapseTimer);
            collapseTimer = 0;
        }

        function setMenuOpen(open) {
            cancelCollapse();
            menuOpen = open;
            if (gallery) gallery.setMenuOpen(open);
            controls.style.display = open ? "flex" : "none";
            // Fix the measured row width before expanded controls enter the layout.
            if (open && !controls.style.width && controls.offsetWidth) {
                controls.style.width = controls.offsetWidth + "px";
            }
            menuButton.textContent = menuButton.title + " " + gameToolsUI.disclosure[open ? "open" : "closed"];
            menuButton.setAttribute("aria-expanded", String(open));
            if (!open) {
                closeAutoPanel();
                if (buttons.gold) buttons.gold.closePanel();
            }
            positionToolbar();
        }

        function ensureControls() {
            if (typeof document === "undefined" || !document.body) return;
            if (controls && controls.parentNode) return;
            toolbar = document.createElement("div");
            toolbar.id = "renpylens-qol-toolbar";
            toolbar.style.cssText = [
                "position:fixed", "top:10px", "right:10px", "z-index:2147483646",
                "display:none", "width:max-content", "max-width:100vw", "gap:4px", "align-items:center",
                "pointer-events:auto", "user-select:none", "touch-action:none",
                "opacity:" + gameToolsUI.behavior.idle_opacity,
                "transition:opacity " + gameToolsUI.behavior.fade_duration + "s ease"
            ].join(";");
            menuButton = document.createElement("button");
            menuButton.type = "button";
            menuButton.title = ({zh_CN:"RPGM 工具",zh_TW:"RPGM 工具",ja_JP:"RPGM ツール",ko_KR:"RPGM 도구",ru_RU:"Инструменты RPGM"})[qolLocale] || "RPGM Tools";
            menuButton.style.cssText = gameToolsUI.styles.menu;
            menuButton.setAttribute("aria-controls", "renpylens-qol-controls");
            var suppressMenuClick = false;
            menuButton.addEventListener("click", function() {
                if (suppressMenuClick) {
                    suppressMenuClick = false;
                    return;
                }
                setMenuOpen(!menuOpen);
            });
            toolbar.appendChild(menuButton);
            controls = document.createElement("div");
            controls.id = "renpylens-qol-controls";
            controls.style.cssText = gameToolsUI.styles.panel;
            toolbar.appendChild(controls);
            ["pointerdown", "pointermove", "pointerup", "mousedown", "mousemove",
             "mouseup", "touchstart", "touchmove", "touchend", "click",
             "dblclick", "contextmenu", "wheel"]
                .forEach(function(name) {
                    controls.addEventListener(name, blockControlPointerEvent, false);
                    toolbar.addEventListener(name, blockControlPointerEvent, false);
                });
            function setToolbarActive(active) {
                toolbar.style.opacity = String(active ? 1 : gameToolsUI.behavior.idle_opacity);
            }
            function containsPointer(event) {
                var header = menuButton.getBoundingClientRect();
                var panel = controls.getBoundingClientRect();
                var x = event.clientX, y = event.clientY;
                var insideHeader = x >= header.left && x < header.right && y >= header.top && y < header.bottom;
                var insidePanel = menuOpen && x >= panel.left && x < panel.right && y >= panel.top && y < panel.bottom;
                var insideGap = menuOpen && x >= Math.max(header.left, panel.left) &&
                    x < Math.min(header.right, panel.right) && y >= header.bottom && y < panel.top;
                return insideHeader || insidePanel || insideGap;
            }
            function hoverToolbar(inside, enter) {
                var entering = inside && !pointerInside;
                pointerInside = inside;
                setToolbarActive(inside || !!drag || controlPointerDown);
                if (inside || drag || controlPointerDown) cancelCollapse();
                else if (menuOpen && !collapseTimer) {
                    collapseTimer = window.setTimeout(function() {
                        collapseTimer = 0;
                        setMenuOpen(false);
                    }, (gameToolsUI.behavior.collapse_delay || 0.6) * 1000);
                }
                if (entering && enter && !drag && !controlPointerDown && !menuOpen) setMenuOpen(true);
            }
            var pointerDrag = !!window.PointerEvent;
            toolbar.addEventListener(pointerDrag ? "pointerenter" : "mouseenter", function(event) {
                hoverToolbar(true, event.pointerType !== "touch" && !event.buttons);
            });
            toolbar.addEventListener(pointerDrag ? "pointerleave" : "mouseleave", function(event) {
                hoverToolbar(containsPointer(event), false);
            });
            menuButton.addEventListener(pointerDrag ? "pointerdown" : "mousedown", function(event) {
                if (event.button !== 0) return;
                suppressMenuClick = false;
                drag = {
                    x:event.clientX - toolbar.offsetLeft, y:event.clientY - toolbar.offsetTop,
                    startX:event.clientX, startY:event.clientY, id:event.pointerId, moved:false
                };
                if (pointerDrag) menuButton.setPointerCapture(event.pointerId);
                setToolbarActive(true);
            });
            toolsContext.listen.bind(null, document)(pointerDrag ? "pointermove" : "mousemove", function(event) {
                hoverToolbar(containsPointer(event), event.pointerType !== "touch" && !event.buttons);
                if (!drag || (pointerDrag && event.pointerId !== drag.id)) return;
                var dx = event.clientX - drag.startX;
                var dy = event.clientY - drag.startY;
                if (!drag.moved && dx * dx + dy * dy < Math.pow(gameToolsUI.behavior.drag_threshold, 2)) return;
                drag.moved = true;
                menuButton.style.cursor = "grabbing";
                toolbar.style.left = (event.clientX - drag.x) + "px";
                toolbar.style.top = (event.clientY - drag.y) + "px";
                positionToolbar();
                blockControlPointerEvent(event);
            }, true);
            function endDrag(event) {
                if (!drag) {
                    if (controlPointerDown) {
                        controlPointerDown = false;
                        hoverToolbar(containsPointer(event), false);
                    }
                    return;
                }
                if (pointerDrag && event.pointerId !== drag.id) return;
                var pointerId = drag.id;
                suppressMenuClick = drag.moved || event.type === "pointercancel" || event.type === "lostpointercapture";
                drag = null;
                controlPointerDown = false;
                menuButton.style.cursor = "pointer";
                if (pointerDrag && menuButton.hasPointerCapture(pointerId)) menuButton.releasePointerCapture(pointerId);
                hoverToolbar(containsPointer(event), false);
                blockControlPointerEvent(event);
            }
            toolsContext.listen.bind(null, document)(pointerDrag ? "pointerup" : "mouseup", endDrag, true);
            if (pointerDrag) {
                toolsContext.listen(document, "pointercancel", endDrag, true);
                menuButton.addEventListener("pointercancel", endDrag);
                menuButton.addEventListener("lostpointercapture", endDrag);
            }
            document.body.appendChild(toolbar);
            setMenuOpen(false);
            guardRpgMakerTouchInput();
            if (document.addEventListener) {
                toolsContext.listen.bind(null, document)(pointerDrag ? "pointerdown" : "mousedown", function(event) {
                    if (drag || eventBelongsToControls(event)) {
                        controlPointerDown = true;
                        cancelCollapse();
                        return;
                    }
                    setMenuOpen(false);
                    if (!event || event.button === undefined || event.button === 0) {
                        if (!messageHasInteractiveInput(currentMessageWindow())) {
                            disableAutoAdvance();
                        }
                    }
                }, true);
                if (!pointerDrag) {
                    toolsContext.listen.bind(null, document)("touchstart", function(event) {
                        if (drag || eventBelongsToControls(event)) {
                            controlPointerDown = true;
                            cancelCollapse();
                            return;
                        }
                        setMenuOpen(false);
                        if (!messageHasInteractiveInput(currentMessageWindow())) {
                            disableAutoAdvance();
                        }
                    }, true);
                }
                toolsContext.listen(document, "mouseleave", function() { hoverToolbar(false, false); }, false);
            }
            if (typeof window !== "undefined" && window.addEventListener) {
                toolsContext.listen(window, "blur", function() {
                    drag = null;
                    controlPointerDown = pointerInside = false;
                    menuButton.style.cursor = "pointer";
                    setMenuOpen(false);
                    setToolbarActive(false);
                }, false);
                toolsContext.listen(window, "resize", positionToolbar, false);
            }
            if (featureEnabled("textVisibility")) makeSegmentedControl([
                ["hideName", function() { toggleVisibility("hide_name"); }],
                ["hideDialogue", function() { toggleVisibility("hide_dialogue"); }]
            ]);
            if (featureEnabled("textSpeed")) makeButton("textSpeed", cycleTextSpeed);
            if (featureEnabled("messageOpacity")) makeButton("opacity", cycleMessageOpacity);
            if (featureEnabled("autoAdvance")) makeAutoControl();
            if (featureEnabled("dialogueRollback")) {
                makeButton("dialogueRollback", rollbackDialogueInteraction);
            }
            if (featureEnabled("saveAnywhere")) makeButton("saveAnywhere", openSaveAnywhere);
            if (gallery) makeButton("gallery", gallery.toggle);
            if (featureEnabled("gold")) {
                buttons.gold = require("./gold").create(toolsContext, text, positionToolbar, toast);
                controls.appendChild(buttons.gold.container);
            }
            if (featureEnabled("moveSpeed") || featureEnabled("through")) {
                makeExplorationControl();
            }
            if (featureEnabled("encounters")) makeButton("encounters", toggleEncounters);
            if (featureEnabled("battleVictory")) makeBattleOutcomeControl();
        }

        function paintButton(button, label, enabled) {
            if (!button) return;
            button.textContent = label + ": " + text[enabled ? "on" : "off"];
            button.style.background = enabled ? gameToolsUI.colors.active : gameToolsUI.colors.button;
            button.setAttribute("aria-pressed", String(enabled));
        }

        var originalSystemInitialize = Game_System.prototype.initialize;
        toolsContext.replace(Game_System.prototype, "initialize", function() {
            originalSystemInitialize.call(this);
            this._rpgMakerQoL = {
                textSpeed: "normal", speed: false, through: false, noEncounters: false,
                messageOpacity: 100, autoAdvance: false, autoAdvanceSpeed: 50
            };
        });

        var originalIsThrough = Game_Player.prototype.isThrough;
        toolsContext.replace(Game_Player.prototype, "isThrough", function() {
            var data = state();
            return !!(featureEnabled("through") && data && data.through) ||
                originalIsThrough.call(this);
        });

        var originalRealMoveSpeed = Game_Player.prototype.realMoveSpeed;
        toolsContext.replace(Game_Player.prototype, "realMoveSpeed", function() {
            var speed = originalRealMoveSpeed.call(this);
            var data = state();
            return featureEnabled("moveSpeed") && data && data.speed ? Math.max(speed, 6) : speed;
        });

        // A number of RPG Maker games wait forever when a non-skippable
        // forced move route is blocked by another character. Preserve normal
        // routes, but let a genuinely stationary route advance after two
        // seconds so an autorun cutscene cannot permanently lock player input.
        var originalUpdateWaitMode = Game_Interpreter.prototype.updateWaitMode;
        if (typeof originalUpdateWaitMode === "function") {
            toolsContext.replace(Game_Interpreter.prototype, "updateWaitMode", function() {
                var character = this._waitMode === "route" ? this._character : null;
                var route = character && character._moveRoute;
                var stationary = !!(character && character._moveRouteForcing && route &&
                    !route.skippable && Number(character._waitCount || 0) <= 0 &&
                    (!character.isMoving || !character.isMoving()));
                if (stationary) {
                    var key = [character._moveRouteIndex, character._x, character._y].join(":");
                    if (this._renpyLensRouteStallKey === key) {
                        this._renpyLensRouteStallFrames = Number(this._renpyLensRouteStallFrames || 0) + 1;
                    } else {
                        this._renpyLensRouteStallKey = key;
                        this._renpyLensRouteStallFrames = 1;
                    }
                    if (this._renpyLensRouteStallFrames >= 120) route.skippable = true;
                } else {
                    this._renpyLensRouteStallKey = null;
                    this._renpyLensRouteStallFrames = 0;
                }
                return originalUpdateWaitMode.call(this);
            });
        }

        var originalExecuteEncounter = Game_Player.prototype.executeEncounter;
        toolsContext.replace(Game_Player.prototype, "executeEncounter", function() {
            var data = state();
            if (featureEnabled("encounters") && data && data.noEncounters) {
                this.makeEncounterCount();
                return false;
            }
            return originalExecuteEncounter.call(this);
        });

        // Guard the earlier eligibility check as well as executeEncounter.
        // Some encounter plugins consult canEncounter directly and bypass the
        // stock executeEncounter implementation.
        var originalCanEncounter = Game_Player.prototype.canEncounter;
        if (typeof originalCanEncounter === "function") {
            toolsContext.replace(Game_Player.prototype, "canEncounter", function() {
                var data = state();
                if (featureEnabled("encounters") && data && data.noEncounters) {
                    return false;
                }
                return originalCanEncounter.call(this);
            });
        }

        function messageIsBusy() {
            try {
                return typeof $gameMessage !== "undefined" && $gameMessage &&
                    typeof $gameMessage.isBusy === "function" && $gameMessage.isBusy();
            } catch (error) {
                return false;
            }
        }

        function isImmediateTouchBattle(event) {
            if (!event || Number(event._trigger) !== 2) return false;
            var list = null;
            try {
                if (typeof event.list === "function") list = event.list();
                if (!list && typeof event.page === "function" && event.page()) {
                    list = event.page().list;
                }
            } catch (error) {
                return false;
            }
            if (!Array.isArray(list)) return false;
            for (var index = 0; index < list.length; index += 1) {
                var code = Number((list[index] || {}).code || 0);
                if (code === 0 || code === 108 || code === 408) continue;
                return code === 301;
            }
            return false;
        }

        // Parallel common events (for example a companion conversation) do
        // not make Game_Map.isEventRunning() true in RPG Maker MV. Without an
        // extra guard, a moving event can therefore start a battle while a
        // dialogue or choice window is active and leave $gameMessage corrupt
        // across the scene transition. Also treat touch events whose first
        // real command is Battle Processing as roaming map encounters. This
        // leaves explicit story battles and player-triggered battles intact.
        if (typeof Game_Event !== "undefined" && Game_Event &&
                typeof Game_Event.prototype.checkEventTriggerTouch === "function") {
            var originalCheckEventTriggerTouch = Game_Event.prototype.checkEventTriggerTouch;
            toolsContext.replace(Game_Event.prototype, "checkEventTriggerTouch", function() {
                if (messageIsBusy()) return;
                var data = state();
                if (featureEnabled("encounters") && data && data.noEncounters &&
                        isImmediateTouchBattle(this)) {
                    return;
                }
                return originalCheckEventTriggerTouch.apply(this, arguments);
            });
        }

        if (featureEnabled("dialogueRollback") && typeof Game_Event !== "undefined" &&
                Game_Event && typeof Game_Event.prototype.start === "function") {
            var originalGameEventStart = Game_Event.prototype.start;
            toolsContext.replace(Game_Event.prototype, "start", function() {
                captureDialogueRollbackCheckpoint(this);
                return originalGameEventStart.apply(this, arguments);
            });
        }

        if (featureEnabled("dialogueRollback") &&
                typeof Game_Interpreter.prototype.terminate === "function") {
            var originalInterpreterTerminate = Game_Interpreter.prototype.terminate;
            toolsContext.replace(Game_Interpreter.prototype, "terminate", function() {
                var result = originalInterpreterTerminate.apply(this, arguments);
                clearDialogueRollbackCheckpoint(this);
                return result;
            });
        }

        var originalSceneUpdate = Scene_Base.prototype.update;
        toolsContext.replace(Scene_Base.prototype, "update", function() {
            originalSceneUpdate.call(this);
            refreshControls();
        });
        refreshQoL = refreshControls;

        toolsContext.listen.bind(null, document)("keydown", function(event) {
            if (event.key === "Escape" && menuOpen) {
                setMenuOpen(false);
                event.stopImmediatePropagation();
                return;
            }
            if (eventBelongsToControls(event) && event.target && event.target.type === "number") {
                event.stopImmediatePropagation();
                return;
            }
            if (event.repeat) return;
            if (shortcutMatches(event, shortcuts.rpgmaker_save_anywhere) && featureEnabled("saveAnywhere")) {
                event.preventDefault();
                openSaveAnywhere();
                return;
            }
            if (shortcutMatches(event, shortcuts.rpgmaker_dialogue_rollback) && featureEnabled("dialogueRollback")) {
                event.preventDefault();
                rollbackDialogueInteraction();
                return;
            }
            if (shortcutMatches(event, shortcuts.rpgmaker_move_speed) && featureEnabled("moveSpeed")) toggleSpeed();
            else if (shortcutMatches(event, shortcuts.rpgmaker_through) && featureEnabled("through")) toggleThrough();
            else if (shortcutMatches(event, shortcuts.rpgmaker_encounters) && featureEnabled("encounters")) toggleEncounters();
            else if (shortcutMatches(event, shortcuts.rpgmaker_battle_victory) && featureEnabled("battleVictory")) winBattle();
            else return;
            event.preventDefault();
        }, true);

        function revealPhase(win) {
            var bridge = window.__renpyLensBridge;
            return bridge && bridge.nativeRevealPhase ? bridge.nativeRevealPhase(win) : null;
        }
        var originalUpdateMessage = Window_Message.prototype.updateMessage;
        toolsContext.replace(Window_Message.prototype, "updateMessage", function() {
            var data = state();
            var mode = featureEnabled("textSpeed") && data ? data.textSpeed : "normal";
            var phase = revealPhase(this), page = this._textState;
            if (mode === "normal" || (phase && phase !== "revealing")) return originalUpdateMessage.apply(this, arguments);
            if (mode === "instant") {
                var previousShowFast = this._showFast;
                this._showFast = true;
                try { return originalUpdateMessage.apply(this, arguments); }
                finally { this._showFast = previousShowFast; }
            }
            var firstResult = originalUpdateMessage.apply(this, arguments);
            phase = revealPhase(this);
            if (firstResult && page && this._textState===page && (!phase || phase==="revealing") && !this.pause && !(this._waitCount > 0)) {
                return originalUpdateMessage.apply(this, arguments) || firstResult;
            }
            return firstResult;
        });

        var originalUpdateBackground = Window_Message.prototype.updateBackground;
        if (typeof originalUpdateBackground === "function") {
            toolsContext.replace(Window_Message.prototype, "updateBackground", function() {
                var result = originalUpdateBackground.apply(this, arguments);
                applyMessageOpacity(this);
                return result;
            });
        }

        var originalUpdateBackgroundDimmer = Window_Message.prototype.updateBackgroundDimmer;
        if (typeof originalUpdateBackgroundDimmer === "function") {
            toolsContext.replace(Window_Message.prototype, "updateBackgroundDimmer", function() {
                var result = originalUpdateBackgroundDimmer.apply(this, arguments);
                var data = state();
                if (featureEnabled("messageOpacity") && data && data.messageOpacity !== 100 &&
                        this._dimmerSprite) {
                    this._dimmerSprite.opacity = Math.round(
                        Number(this.openness || 255) * data.messageOpacity / 100
                    );
                }
                return result;
            });
        }

        function autoAdvanceDelayFrames() {
            var raw = "";
            try { raw = String($gameMessage.allText() || ""); } catch (error) {}
            var readable = raw.replace(/\\[A-Za-z]+\[[^\]]*\]|\\[.\\|!><^{}]/g, "");
            var baseDelay = Math.max(120, Math.min(360, 90 + readable.length * 3));
            var data = state();
            var speed = data ? data.autoAdvanceSpeed : 50;
            var factor;
            if (speed <= 33) {
                // Preserve the former full range in roughly the first third.
                factor = 1.5 - speed / 33;
            } else {
                // The remaining range continues from the former maximum
                // (0.5x delay) down to a very fast 0.05x delay.
                factor = 0.5 - ((speed - 33) / 67) * 0.45;
            }
            return Math.max(6, Math.round(baseDelay * factor));
        }

        var originalUpdateInput = Window_Message.prototype.updateInput;
        if (typeof originalUpdateInput === "function") {
            toolsContext.replace(Window_Message.prototype, "updateInput", function() {
                var triggered = false;
                try {
                    triggered = !messageHasInteractiveInput(this) &&
                        typeof this.isTriggered === "function" && this.isTriggered();
                } catch (error) {}
                var result = originalUpdateInput.apply(this, arguments);
                if (triggered) {
                    disableAutoAdvance();
                }
                var data = state();
                if (!featureEnabled("autoAdvance") || !data || !data.autoAdvance ||
                        !this.pause || messageHasInteractiveInput(this)) {
                    this._renpyLensAutoFrames = null;
                    return result;
                }
                var phase = revealPhase(this);
                if ((phase && phase!=="complete") || (this._textState && this._textState.index < this._textState.text.length)) {
                    this._renpyLensAutoFrames = null;
                    return result;
                }
                if (this._renpyLensAutoFrames == null) {
                    this._renpyLensAutoFrames = autoAdvanceDelayFrames();
                }
                this._renpyLensAutoFrames -= 1;
                if (this._renpyLensAutoFrames <= 0) {
                    var bridge=window.__renpyLensBridge;
                    if (bridge && bridge.waitingForTranslation && bridge.waitingForTranslation()) return true;
                    this._renpyLensAutoFrames = null;
                    this.pause = false;
                    this._textState = null;
                    this.terminateMessage();
                }
                return true;
            });
        }
    
        actions = {gallery:gallery ? gallery.toggle : function() { toast(text.galleryUnsupported); },dialogue_rollback:rollbackDialogueInteraction,save_anywhere:openSaveAnywhere,
            move_speed:toggleSpeed,through:toggleThrough,encounters:toggleEncounters,battle_victory:winBattle};
        toolsContext.defer(function() {
            window.clearTimeout(toastTimer);
            cancelCollapse();
            if (toolbar && toolbar.parentNode) toolbar.parentNode.removeChild(toolbar);
            var scene = typeof SceneManager !== "undefined" ? SceneManager._scene : null;
            var message = scene && scene._messageWindow;
            if (message && typeof message.updateBackground === "function") {
                var wasEnabled = qolEnabled;
                qolEnabled = false;
                message.updateBackground();
                if (typeof message.updateBackgroundDimmer === "function") message.updateBackgroundDimmer();
                qolEnabled = wasEnabled;
            }
        });
    }
    return {
        call: function(method, params) {
            if (method === "configure") {
                var rebuild = !toolsContext || qolEnabled !== params.options.enabled || qolLocale !== params.options.locale ||
                    JSON.stringify(qolFeatures) !== JSON.stringify(params.options.features) ||
                    JSON.stringify(shortcuts) !== JSON.stringify(params.shortcuts);
                hideName = params.options.hide_name === true;
                hideDialogue = params.options.hide_dialogue === true;
                if (!rebuild) {
                    if (refreshQoL) refreshQoL();
                    return {enabled:qolEnabled,features:qolFeatures,hide_name:hideName,hide_dialogue:hideDialogue};
                }
                if (toolsContext) toolsContext.close();
                refreshQoL = null;
                actions = {};
                qolEnabled = params.options.enabled;
                qolLocale = params.options.locale;
                qolFeatures = params.options.features;
                shortcuts = params.shortcuts;
                dialogueRollbackCheckpoint = null;
                toolsContext = context.scope();
                if (qolEnabled) setupQoL();
                if (refreshQoL) refreshQoL();
            } else if (method === "action") {
                if (!actions[params.command]) throw new Error("Tool is not enabled");
                actions[params.command]();
            } else if (method !== "status") throw new Error("Unknown RPGM tool method");
            return {enabled:qolEnabled,features:qolFeatures,hide_name:hideName,hide_dialogue:hideDialogue};
        },
        close: function() {
            qolEnabled = false;
            if (toolsContext) toolsContext.close();
            return null;
        }
    };
};

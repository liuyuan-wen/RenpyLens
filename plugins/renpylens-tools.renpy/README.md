# Ren’Py tools / Ren’Py 工具

Enable this plugin on the Plugins page, select a supported game, and open **Ren’Py tools** on Home. Select the features to make available; use them in the in-game toolbar. This plugin is disabled by default.

在插件页启用此插件，选择支持的游戏，再点击主页工具按钮。选择需要的功能，在游戏内工具栏使用。插件默认停用。

Hover the in-game toolbar to expand it. Moving away for 0.6 seconds collapses it; returning or dragging keeps it open.

鼠标悬停游戏内工具栏即可展开，离开 0.6 秒后收起；移回或拖动时保持展开。

**Hide original text:** enable this feature in the Home tool console to show the two in-game buttons. Use them to hide names and dialogue separately. Disabling the feature removes the buttons and restores the text. Settings are remembered per game.

**隐藏原文：**在主页工具控制台启用此功能，游戏内便会显示两个并排按钮，分别控制姓名与对白。关闭此功能会移除按钮并恢复原文显示，设置按游戏记忆。

**Auto-advance:** click **Auto** in the game to start and open the speed slider. Drag right to advance faster. The slider collapses when it loses focus; click Auto to reopen it, then click again to stop. Speed is remembered per game. Playback uses Ren’Py's native auto-forward timing and voice waits.

**自动前进：**在游戏内点击“自动”开始并展开速度滑杆，向右更快。滑杆失焦后收起；点击“自动”重新展开，再次点击即可停止。速度按游戏记忆，播放沿用 Ren’Py 原生的文本计时和语音等待。

Edit `plugin.py` or `game/`, then use **Reload**. The game Hook must support game extensions. Disabling restores transient effects; uninstall removes this folder while retaining settings and independent data. Back up local edits first.

修改 `plugin.py` 或 `game/` 后点击“重新加载”。游戏 Hook 需要支持游戏扩展。停用会释放临时效果；卸载保留设置与独立数据，但会删除本目录，修改过源码请先备份。

The `frontend/` source uses the public Web SDK/UI. In the bundled offline development workspace, run `pnpm install` and `pnpm --filter @renpylens-tools/renpy-ui build`. This updates `ui/`; reload the plugin to reopen its window.

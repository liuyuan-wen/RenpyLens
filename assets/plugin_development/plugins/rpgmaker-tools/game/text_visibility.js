/* Clip native message text without changing its bitmap, source or processing. */
exports.create = function(context) {
    "use strict";
    var entries = [];

    function release(entry) {
        // Both Pixi 4 (MV) and Pixi 5 (MZ) clear transform on destruction.
        if (!entry.container.transform) return;
        var parent = entry.container.parent;
        if (entry.sprite.parent === entry.container && parent) {
            var index = parent.getChildIndex(entry.container);
            entry.container.removeChild(entry.sprite);
            parent.addChildAt(entry.sprite, index);
        }
        if (parent) parent.removeChild(entry.container);
        entry.container.mask = null;
        entry.mask.destroy();
        entry.container.destroy({children:false});
    }

    function clip(windowObject, name, used) {
        if (!windowObject || typeof PIXI === "undefined") return;
        var bridge=window.__renpyLensBridge;
        if (bridge && bridge.translatedWindow && bridge.translatedWindow(windowObject)) return;
        var sprite = windowObject._contentsSprite || windowObject._windowContentsSprite;
        if (!sprite || !sprite.parent) return;
        var entry = entries.filter(function(row) { return row.sprite === sprite; })[0];
        if (!entry) {
            var parent = sprite.parent, container = new PIXI.Container(), mask = new PIXI.Graphics();
            var index = parent.getChildIndex(sprite);
            parent.addChildAt(container, index);
            container.addChild(sprite);
            container.addChild(mask);
            container.mask = mask;
            entry = {sprite:sprite,container:container,mask:mask};
            entries.push(entry);
        }
        used.push(entry);
        var graphic = entry.mask;
        graphic.clear();
        var face = !name && typeof $gameMessage.faceName === "function" && $gameMessage.faceName();
        entry.container.renderable = !!face;
        // Faces share the message bitmap in MV/MZ. Keep their native area.
        if (face) {
            var faceWidth = typeof ImageManager !== "undefined" && ImageManager.faceWidth || Window_Base._faceWidth;
            var faceHeight = typeof ImageManager !== "undefined" && ImageManager.faceHeight || Window_Base._faceHeight;
            var rtl = windowObject.isRTL && windowObject.isRTL();
            var width = windowObject.newLineX(), bitmapWidth = windowObject.contents.width;
            var left = rtl ? bitmapWidth - faceWidth - 4 : 0;
            var frame = sprite._frame || {x:0,y:0};
            if (rtl) width = bitmapWidth - left;
            graphic.beginFill(0xffffff);
            graphic.drawRect(left - frame.x, -frame.y, width, faceHeight);
            graphic.endFill();
        }
        graphic.position.set(sprite.x, sprite.y);
        graphic.scale.set(sprite.scale.x, sprite.scale.y);
        graphic.rotation = sprite.rotation;
    }

    function refresh(hideName, hideDialogue) {
        var used = [], scene = SceneManager._scene;
        var message = scene && scene._messageWindow;
        if (message && hideDialogue) clip(message, false, used);
        if (hideName && scene) {
            var names = [scene._nameBoxWindow, message && message._nameBoxWindow, message && message._nameWindow];
            names.forEach(function(name, index) {
                if (name && names.indexOf(name) === index) clip(name, true, used);
            });
        }
        entries = entries.filter(function(entry) {
            if (used.indexOf(entry) >= 0) return true;
            release(entry);
            return false;
        });
    }

    context.defer(function() { entries.forEach(release); entries = []; });
    return {refresh:refresh};
};

/* Native MV/MZ party currency. Amounts are applied once, through gainGold. */
exports.create = function(context, text, positionToolbar, toast) {
    "use strict";
    var theme = context.theme;
    var open = false;
    var container = document.createElement("div");
    // Reserve room before opening, including longer translated action labels.
    var measure = document.createElement("canvas").getContext("2d");
    measure.font = "bold " + theme.metrics.font_size + "px sans-serif";
    var actionWidth = Math.max(measure.measureText("+ " + text.goldIncrease).width,
        measure.measureText("\u2212 " + text.goldDecrease).width) + theme.metrics.button_padding * 2 + 2;
    var minimumWidth = Math.ceil(Math.max(theme.metrics.panel_min_width,
        actionWidth * 2 + theme.metrics.row_gap + theme.metrics.panel_padding * 2 + 2));
    container.style.cssText = "min-width:" + minimumWidth + "px;flex:0 0 auto";
    var toggle = document.createElement("button");
    toggle.type = "button";
    toggle.textContent = text.gold;
    toggle.style.cssText = theme.styles.button + ";width:100%";
    toggle.setAttribute("aria-controls", "renpylens-qol-gold");
    var panel = document.createElement("div");
    panel.id = "renpylens-qol-gold";
    panel.style.cssText = [
        "display:none", "flex-direction:column", "gap:8px", "margin-top:4px", "padding:8px",
        "border:1px solid " + theme.colors.slider_border, "border-radius:5px",
        "background:" + theme.colors.slider_panel, "color:" + theme.colors.foreground,
        "font:12px sans-serif", "box-sizing:border-box"
    ].join(";");
    var balance = document.createElement("div");
    balance.style.cssText = "overflow-wrap:anywhere;line-height:1.4;font-variant-numeric:tabular-nums";
    panel.appendChild(balance);
    var label = document.createElement("label");
    label.style.cssText = "display:flex;align-items:center;gap:8px;color:" + theme.colors.muted;
    var caption = document.createElement("span");
    caption.textContent = text.goldAmount;
    caption.style.cssText = "flex:0 0 auto";
    label.appendChild(caption);
    var amount = document.createElement("input");
    amount.type = "number";
    amount.min = "1";
    amount.max = "9007199254740991";
    amount.step = "1";
    amount.value = "1000";
    amount.setAttribute("aria-label", text.goldAmount);
    amount.setAttribute("aria-describedby", "renpylens-qol-gold-error");
    amount.style.cssText = theme.styles.button + ";width:0;min-width:0;flex:1 1 0;font-weight:normal;cursor:text;user-select:text;text-shadow:none";
    label.appendChild(amount);
    panel.appendChild(label);
    var error = document.createElement("div");
    error.id = "renpylens-qol-gold-error";
    error.setAttribute("role", "status");
    error.style.cssText = "display:none;color:" + theme.colors.error + ";line-height:1.4";
    panel.appendChild(error);
    var row = document.createElement("div");
    row.style.cssText = "display:flex;gap:6px";
    function makeAction(sign, label) {
        var button = document.createElement("button");
        button.type = "button";
        button.textContent = (sign > 0 ? "+ " : "\u2212 ") + label;
        button.style.cssText = theme.styles.button + ";width:0;flex:1 1 0;box-shadow:none";
        button.addEventListener("mouseenter", function() { button.style.background = theme.colors.hover; });
        button.addEventListener("mouseleave", function() { button.style.background = theme.colors.button; });
        button.addEventListener("click", function(event) {
            event.preventDefault();
            event.stopPropagation();
            changeGold(sign);
        });
        row.appendChild(button);
        return button;
    }
    var decrease = makeAction(-1, text.goldDecrease);
    var increase = makeAction(1, text.goldIncrease);
    panel.appendChild(row);
    container.appendChild(toggle);
    container.appendChild(panel);

    function party() {
        return typeof $gameParty !== "undefined" && $gameParty &&
            typeof $gameParty.gold === "function" && typeof $gameParty.gainGold === "function"
            ? $gameParty : null;
    }
    function readAmount() {
        var value = Number(amount.value);
        return isFinite(value) && value > 0 && value <= 9007199254740991 && Math.floor(value) === value
            ? value : null;
    }
    function money(value) {
        var unit = typeof TextManager !== "undefined" ? TextManager.currencyUnit : "";
        return String(value) + (unit ? " " + unit : "");
    }
    function refresh() {
        var current = party();
        toggle.disabled = !current;
        toggle.style.opacity = current ? "1" : String(theme.metrics.disabled_opacity);
        toggle.title = current ? "" : text.goldUnavailable;
        toggle.setAttribute("aria-expanded", String(open));
        if (!open) return;
        balance.textContent = text.goldBalance + ": " + (current ? money(current.gold()) : "\u2014");
        var invalid = readAmount() === null;
        amount.setAttribute("aria-invalid", String(invalid));
        if (!error.textContent || error.textContent === text.goldInvalid) {
            error.textContent = invalid ? text.goldInvalid : "";
            error.style.display = invalid ? "block" : "none";
        }
        [decrease, increase].forEach(function(button) {
            button.disabled = !current || invalid;
            button.style.opacity = button.disabled ? String(theme.metrics.disabled_opacity) : "1";
        });
    }
    function changeGold(sign) {
        var current = party(), value = readAmount();
        if (!current || value === null) return;
        try {
            var before = current.gold();
            current.gainGold(sign * value);
            var after = current.gold(), delta = after - before;
            error.textContent = "";
            error.style.display = "none";
            refresh();
            toast((delta > 0 ? "+" : "") + money(delta) + "  ·  " + text.goldBalance + ": " + money(after));
        } catch (reason) {
            error.textContent = text.goldFailed;
            error.style.display = "block";
            console.error("RPGM tools: gainGold failed", reason);
        }
        positionToolbar();
    }
    function closePanel() {
        open = false;
        panel.style.display = "none";
        toggle.setAttribute("aria-expanded", "false");
        if (document.activeElement === amount) amount.blur();
    }
    toggle.addEventListener("click", function(event) {
        event.preventDefault();
        event.stopPropagation();
        if (open) closePanel();
        else {
            open = true;
            panel.style.display = "flex";
            refresh();
        }
        positionToolbar();
    });
    amount.addEventListener("input", function() {
        error.textContent = "";
        refresh();
        positionToolbar();
    });
    amount.addEventListener("focus", function() {
        amount.style.borderColor = theme.colors.accent;
        if (typeof Input !== "undefined" && Input && typeof Input.clear === "function") Input.clear();
    });
    amount.addEventListener("blur", function() { amount.style.borderColor = theme.colors.border; });
    context.defer(closePanel);
    refresh();
    return {container:container, refresh:refresh, closePanel:closePanel};
};

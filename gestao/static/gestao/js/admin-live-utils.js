(function () {
    window.GestaoAdmin = window.GestaoAdmin || {};

    function escapeHTML(value) {
        const element = document.createElement("span");
        element.textContent = value;
        return element.innerHTML;
    }

    function displayElement(cell, key, namespace) {
        let display = cell.querySelector(`[data-${namespace}-${key}-display]`);
        if (display) {
            return display;
        }

        display = Array.from(cell.querySelectorAll("p, span, div")).find((element) => {
            return !element.querySelector("input, select, textarea") && element.textContent.trim() !== "";
        });
        if (!display) {
            display = document.createElement("span");
            cell.appendChild(display);
        }
        display.dataset[`${namespace}${key.charAt(0).toUpperCase()}${key.slice(1)}Display`] = "1";
        return display;
    }

    function decimalBR(value) {
        if (!value) {
            return 0;
        }
        const normalized = String(value).replace(/\./g, "").replace(",", ".");
        const parsed = Number.parseFloat(normalized);
        return Number.isFinite(parsed) ? parsed : 0;
    }

    function moneyBR(value) {
        return (value || 0).toLocaleString("pt-BR", {
            style: "currency",
            currency: "BRL",
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
        });
    }

    function moneyMarkup(value) {
        if (!value || value === "-") {
            return "-";
        }
        const amount = String(value).replace("R$", "").trim();
        return '<span class="money-cell"><span class="money-cell__currency">R$</span><span class="money-cell__value">' + escapeHTML(amount) + "</span></span>";
    }

    function pendenteBadge() {
        return '<span class="belf-badge belf-badge--amber">Sem preço de compra</span>';
    }

    window.GestaoAdmin.displayElement = displayElement;
    window.GestaoAdmin.decimalBR = decimalBR;
    window.GestaoAdmin.moneyBR = moneyBR;
    window.GestaoAdmin.moneyMarkup = moneyMarkup;
    window.GestaoAdmin.pendenteBadge = pendenteBadge;
})();

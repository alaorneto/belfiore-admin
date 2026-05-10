(function () {
    const utils = window.GestaoAdmin || {};

    function closestRow(element) {
        return element.closest("tr") || element.closest(".form-group") || element.closest(".form-row") || element.parentElement;
    }

    function isTemplateElement(element) {
        const marker = `${element.id || ""} ${element.name || ""}`;
        return marker.indexOf("__prefix__") !== -1;
    }

    function decimalBR(value) {
        if (utils.decimalBR) {
            return utils.decimalBR(value);
        }
        if (!value) {
            return 0;
        }
        const parsed = Number.parseFloat(String(value).replace(/\./g, "").replace(",", "."));
        return Number.isFinite(parsed) ? parsed : 0;
    }

    function moneyBR(value) {
        if (utils.moneyBR) {
            return utils.moneyBR(value);
        }
        return (value || 0).toLocaleString("pt-BR", {
            currency: "BRL",
            maximumFractionDigits: 2,
            minimumFractionDigits: 2,
            style: "currency",
        });
    }

    function moneyMarkup(value) {
        if (utils.moneyMarkup) {
            return utils.moneyMarkup(moneyBR(value));
        }
        return moneyBR(value);
    }

    function setPrice(row, price) {
        const display = row.querySelector("[data-venda-item-preco-display]") || row.querySelector(".field-preco_unitario_formatado");
        if (!display) {
            return;
        }
        display.dataset.vendaItemPreco = String(price || 0);
        display.innerHTML = price ? moneyMarkup(price) : "-";
    }

    function rowPrice(row) {
        const display = row.querySelector("[data-venda-item-preco-display]");
        return Number.parseFloat((display && display.dataset.vendaItemPreco) || "0") || 0;
    }

    function updateTotal(row) {
        if (!row) {
            return;
        }
        const quantidadeInput = row.querySelector("input[name$='-quantidade'], input[name='quantidade']");
        const totalDisplay = row.querySelector("[data-venda-item-total-display]") || row.querySelector(".field-total, .field-total_formatado");
        if (!totalDisplay) {
            return;
        }
        const quantidade = decimalBR(quantidadeInput ? quantidadeInput.value : "0");
        const total = quantidade * rowPrice(row);
        totalDisplay.innerHTML = total ? moneyMarkup(total) : "-";
    }

    function produtoPriceUrl(productId) {
        return `/admin/gestao/venda/produto/${productId}/preco/`;
    }

    async function updatePriceFromProduct(select) {
        const row = closestRow(select);
        if (!row || isTemplateElement(select)) {
            return;
        }
        if (!select.value) {
            setPrice(row, 0);
            updateTotal(row);
            return;
        }

        try {
            const response = await fetch(produtoPriceUrl(select.value), {
                credentials: "same-origin",
                headers: { Accept: "application/json" },
            });
            if (!response.ok) {
                throw new Error("Não foi possível buscar o preço do produto.");
            }
            const data = await response.json();
            setPrice(row, Number.parseFloat(data.preco || "0") || 0);
            updateTotal(row);
        } catch (error) {
            setPrice(row, 0);
            updateTotal(row);
        }
    }

    function bindRow(row) {
        if (!row || row.dataset.vendaItemBound === "1") {
            return;
        }
        row.dataset.vendaItemBound = "1";

        const quantidadeInput = row.querySelector("input[name$='-quantidade'], input[name='quantidade']");
        const produtoSelect = row.querySelector("select[name$='-produto'], select[name='produto']");

        if (quantidadeInput && !isTemplateElement(quantidadeInput)) {
            quantidadeInput.addEventListener("input", function () {
                updateTotal(row);
            });
            quantidadeInput.addEventListener("change", function () {
                updateTotal(row);
            });
        }

        if (produtoSelect && !isTemplateElement(produtoSelect)) {
            produtoSelect.addEventListener("change", function () {
                updatePriceFromProduct(produtoSelect);
            });
            if (window.django && django.jQuery) {
                django.jQuery(produtoSelect).on("change select2:select select2:clear", function () {
                    updatePriceFromProduct(produtoSelect);
                });
            }
        }

        updateTotal(row);
    }

    function bindVendaItems(root) {
        root.querySelectorAll("select[name$='-produto'], select[name='produto']").forEach(function (select) {
            bindRow(closestRow(select));
        });
    }

    document.addEventListener("DOMContentLoaded", function () {
        bindVendaItems(document);
    });

    document.addEventListener("formset:added", function (event) {
        bindVendaItems(event.target);
    });
})();

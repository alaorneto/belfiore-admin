(function () {
    function valueFor(row, index, type) {
        const cell = row.children[index];
        if (!cell) {
            return "";
        }
        if (type === "number") {
            return Number((cell.dataset.sort || cell.textContent).replace(/\./g, "").replace(",", ".")) || 0;
        }
        if (type === "date") {
            const raw = cell.dataset.sort || cell.textContent.trim();
            const parts = raw.split("/");
            if (parts.length === 3) {
                return `${parts[2]}-${parts[1]}-${parts[0]}`;
            }
            return raw;
        }
        return (cell.dataset.sort || cell.textContent).trim().toLocaleLowerCase("pt-BR");
    }

    function sortTable(button) {
        const table = button.closest("table");
        if (!table) {
            return;
        }

        const index = Number(button.dataset.estoqueSort);
        const type = button.dataset.estoqueSortType || "text";
        const direction = button.dataset.estoqueDirection === "asc" ? "desc" : "asc";
        button.dataset.estoqueDirection = direction;

        const groups = Array.from(table.querySelectorAll("tbody")).filter((tbody) => tbody.querySelector("tr[data-estoque-row]"));
        groups.sort((leftGroup, rightGroup) => {
            const left = leftGroup.querySelector("tr[data-estoque-row]");
            const right = rightGroup.querySelector("tr[data-estoque-row]");
            const leftValue = valueFor(left, index, type);
            const rightValue = valueFor(right, index, type);
            if (leftValue < rightValue) {
                return direction === "asc" ? -1 : 1;
            }
            if (leftValue > rightValue) {
                return direction === "asc" ? 1 : -1;
            }
            return 0;
        });
        groups.forEach((tbody) => table.appendChild(tbody));
    }

    function filterRows(input) {
        const target = input.dataset.estoqueSearch;
        const root = target ? document.querySelector(target) : document;
        if (!root) {
            return;
        }

        const query = input.value.trim().toLocaleLowerCase("pt-BR");
        root.querySelectorAll("tr[data-estoque-row]").forEach((row) => {
            const hidden = query && !row.dataset.estoqueText.includes(query);
            row.hidden = hidden;
            const group = row.closest("tbody");
            if (group) {
                group.hidden = hidden;
            }
        });
    }

    function activateTab(button) {
        const root = button.closest("[data-estoque-tabs]");
        if (!root) {
            return;
        }
        const target = button.dataset.estoqueTab;
        root.querySelectorAll("[data-estoque-tab]").forEach((tab) => {
            tab.setAttribute("aria-selected", tab === button ? "true" : "false");
        });
        root.querySelectorAll("[data-estoque-panel]").forEach((panel) => {
            panel.hidden = panel.id !== target;
        });
    }

    document.addEventListener("DOMContentLoaded", function () {
        document.querySelectorAll("[data-estoque-tabs]").forEach((root) => {
            const selected = root.querySelector('[data-estoque-tab][aria-selected="true"]') || root.querySelector("[data-estoque-tab]");
            if (selected) {
                activateTab(selected);
            }
        });
        document.querySelectorAll("[data-estoque-tab]").forEach((button) => {
            button.addEventListener("click", () => activateTab(button));
        });
        document.querySelectorAll("[data-estoque-sort]").forEach((button) => {
            button.addEventListener("click", () => sortTable(button));
        });
        document.querySelectorAll("[data-estoque-search]").forEach((input) => {
            input.addEventListener("input", () => filterRows(input));
        });
    });
})();

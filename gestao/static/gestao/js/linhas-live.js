(function () {
    // Controlador comum das "linhas ao vivo" dos formulários de composição
    // (receita × produto). Antes, produto-admin.js e receita-admin-live.js
    // duplicavam ~70% deste ciclo (detectar o tipo da linha, buscar unidade/custo no
    // endpoint /admin/gestao/unidade/<tipo>/<pk>/, religar eventos e monitorar). Aqui
    // fica esse esqueleto; a renderização específica de cada tela vem nos callbacks
    // `aplicar(row, data)` / `limpar(row)` e o que rodar depois de cada atualização
    // (ex.: recalcular o resumo do produto) em `posAtualizar`.
    window.GestaoAdmin = window.GestaoAdmin || {};

    const QTD_SELECTORS = 'input[name$="-quantidade"], input[name$="-horas"]';

    function campoQuantidade(row, tipo) {
        if (tipo === "profissional") {
            return row && row.querySelector('input[name$="-horas"]');
        }
        return row && row.querySelector('input[name$="-quantidade"]');
    }

    // config: { namespace, selectors, tipoDoSelect(select), aplicar(row, data|null),
    //           limpar(row), posAtualizar? }
    window.GestaoAdmin.linhasLive = function (config) {
        const ns = config.namespace;
        const SELECTORS = config.selectors;
        const posAtualizar = config.posAtualizar || function () {};
        // Chave de dataset isolada por namespace (ex.: "produtoLinhaReady").
        const flag = (sufixo) => `${ns}${sufixo}`;

        function seletorPrincipal(row) {
            return row && row.querySelector(SELECTORS);
        }

        async function atualizarLinha(row) {
            const select = seletorPrincipal(row);
            const tipo = select ? config.tipoDoSelect(select) : null;
            if (!row || !select || !tipo) {
                return;
            }
            if (!select.value) {
                config.limpar(row);
                posAtualizar();
                return;
            }
            const quantidade = campoQuantidade(row, tipo);
            const params = new URLSearchParams();
            if (quantidade && quantidade.value) {
                params.set("quantidade", quantidade.value);
            }
            const url = `/admin/gestao/unidade/${tipo}/${select.value}/${params.toString() ? `?${params}` : ""}`;
            try {
                const response = await fetch(url, {headers: {"X-Requested-With": "XMLHttpRequest"}});
                if (!response.ok) {
                    throw new Error("Não foi possível carregar a linha.");
                }
                config.aplicar(row, await response.json());
            } catch (error) {
                config.aplicar(row, null);
            }
            posAtualizar();
        }

        function bindLinhas() {
            document.querySelectorAll(SELECTORS).forEach((select) => {
                if (select.dataset[flag("LinhaReady")]) {
                    return;
                }
                const row = select.closest("tr");
                const quantidade = campoQuantidade(row, config.tipoDoSelect(select));
                select.dataset[flag("LinhaReady")] = "1";
                select.addEventListener("change", () => atualizarLinha(row));
                if (quantidade && !quantidade.dataset[flag("LinhaReady")]) {
                    quantidade.dataset[flag("LinhaReady")] = "1";
                    quantidade.addEventListener("input", () => atualizarLinha(row));
                    quantidade.addEventListener("change", () => atualizarLinha(row));
                }
                if (select.value) {
                    atualizarLinha(row);
                }
            });
        }

        function bindEventosDelegados() {
            if (document.body.dataset[flag("EventosDelegadosReady")]) {
                return;
            }
            document.body.dataset[flag("EventosDelegadosReady")] = "1";
            document.addEventListener("input", function (event) {
                if (event.target && event.target.matches && event.target.matches(QTD_SELECTORS)) {
                    atualizarLinha(event.target.closest("tr"));
                }
            });
            document.addEventListener("change", function (event) {
                if (event.target && event.target.matches && event.target.matches(`${SELECTORS}, ${QTD_SELECTORS}`)) {
                    atualizarLinha(event.target.closest("tr"));
                }
            });
        }

        function atualizarLinhasAlteradas() {
            document.querySelectorAll(SELECTORS).forEach((select) => {
                const row = select.closest("tr");
                const tipo = config.tipoDoSelect(select);
                const quantidade = campoQuantidade(row, tipo);
                const assinatura = [tipo || "", select.value || "", quantidade ? quantidade.value : ""].join("|");
                if (row && row.dataset[flag("LinhaAssinatura")] !== assinatura) {
                    row.dataset[flag("LinhaAssinatura")] = assinatura;
                    atualizarLinha(row);
                }
            });
        }

        function monitorar() {
            if (document.body.dataset[flag("MonitorReady")]) {
                return;
            }
            document.body.dataset[flag("MonitorReady")] = "1";
            atualizarLinhasAlteradas();
            posAtualizar();
            window.setInterval(function () {
                bindLinhas();
                atualizarLinhasAlteradas();
                posAtualizar();
            }, 500);
        }

        return {
            atualizarLinha,
            bindLinhas,
            bindEventosDelegados,
            atualizarLinhasAlteradas,
            monitorar,
        };
    };
})();

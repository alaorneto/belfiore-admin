(function () {
    // Torna a LINHA INTEIRA das listas clicável (abre o detalhe do registro), não só o
    // texto do identificador. Vale para as changelists do admin e para o painel de
    // estoque — ambos usam a tabela `.result-list`. O destino é o <a> da coluna primária.
    // Cliques em controles interativos (caixas de seleção, links, botões, ações) e
    // seleção de texto continuam funcionando normalmente.
    var SELETOR_LINHA = ".result-list > tbody > tr.data-row";
    var CONTROLES = "a, button, input, label, select, textarea, [x-on\\:click], [x-sort\\:handle]";

    function preparar() {
        if (!document.body.classList.contains("change-list") && !document.querySelector(".estoque-painel")) {
            return;
        }
        document.querySelectorAll(SELETOR_LINHA).forEach(function (linha) {
            if (linha.dataset.belfClickReady) {
                return;
            }
            var link = linha.querySelector("th a[href]") || linha.querySelector("td a[href]");
            if (!link) {
                return;
            }
            var destino = link.getAttribute("href");
            if (!destino) {
                return;
            }
            linha.dataset.belfClickReady = "1";
            linha.classList.add("belf-row-clickable");
            linha.addEventListener("click", function (evento) {
                if (evento.target.closest(CONTROLES)) {
                    return;
                }
                if (window.getSelection && String(window.getSelection())) {
                    return; // não atrapalha quem está selecionando texto
                }
                window.location = destino;
            });
        });
    }

    document.addEventListener("DOMContentLoaded", preparar);
    // Reaplica se o Unfold inserir/recriar linhas depois (ex.: ordenação por arrastar).
    document.addEventListener("DOMContentLoaded", function () {
        var alvo = document.querySelector(".result-list");
        if (!alvo) {
            return;
        }
        var observer = new MutationObserver(function () {
            preparar();
        });
        observer.observe(alvo, {childList: true, subtree: true});
    });
})();

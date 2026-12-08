# Demo ao vivo da API Castellani

Com a API rodando em `http://127.0.0.1:8080`, abra a coleção na raiz do repositório com o [Posting 3](https://posting.sh/guide/#installation):

```sh
EDITOR=nvim posting --collection ./requests
```

## Roteiro

Use `Ctrl+G` para encontrar as requisições pelo número e `Ctrl+J` para enviá-las.

| Etapa | O que mostrar |
| --- | --- |
| 01 · Gateway | `200 OK` confirma que o Gateway está pronto. |
| 02 · Captura | Arquive a página pública `https://httpbin.org/html`. O `202 Accepted` devolve `archiveId`, `statusUrl` e o cabeçalho `Location`. |
| 03 · Progresso | Reenvie até ver `status: COMPLETED` e `replay.status: READY`. A indexação é assíncrona: espere também `search.status: READY` antes da etapa 05. |
| 04 · Páginas | Mostre a URL capturada e seu `snapshotId`. |
| 05 · Busca | Mostre como a busca por `Melville` retorna um `snippet` e o `snapshotId` da mesma página. |
| 06 · Snapshot | Mostre a URL e o instante da captura. |
| 07 · WACZ | `206 Partial Content` e `Content-Range: bytes 0-3/…` mostram que o pacote pode ser lido por intervalos. |
| 08 · Replay | `302 Found` aponta para o replay no cabeçalho `Location`. |

O Posting reaproveita os valores das respostas das etapas 02 e 05 na mesma sessão. Se fechar o Posting, recomece pela etapa 02 para preencher os valores novamente.

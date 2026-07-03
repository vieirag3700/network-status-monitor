# 🎓 Guia de Estudo — Network Status Monitor

Este documento explica **cada ficheiro do projeto e porquê de cada decisão**.
Lê-o com o código aberto ao lado. Os ficheiros DevOps (Dockerfile, Compose,
pipeline) estão explicados **linha a linha**; o código Python está explicado
bloco a bloco, porque aí o que interessa é o padrão, não a sintaxe.

---

## 1. A arquitetura em 30 segundos

Três processos, três responsabilidades:

| Serviço   | O que faz                                    | Como corre               |
|-----------|----------------------------------------------|--------------------------|
| `web`     | Dashboard + API JSON (Flask + gunicorn)      | Container 1              |
| `monitor` | Loop de pings, escreve histórico e alertas   | Container 2 (mesma imagem!) |
| `db`      | PostgreSQL — estado partilhado entre os dois | Container 3              |

**Porquê separar web e monitor?** O gunicorn corre 2 workers (2 processos).
Se o loop de pings vivesse dentro da app web, cada worker lançava o seu loop
→ pings duplicados. Separar o worker é o mesmo padrão que verás em sistemas
reais (Celery workers, cron jobs em Kubernetes, etc.): **a mesma imagem, com
comandos diferentes**. Escalas o web sem duplicar a monitorização.

---

## 2. `requirements.txt` — porquê versões fixas?

`flask==3.0.3` em vez de `flask` garante que o build de hoje e o de daqui a
6 meses instalam **exatamente o mesmo código**. Builds reproduzíveis são um
pilar de DevOps: se o CI passou com a versão X, produção corre a versão X.

`requirements-dev.txt` separado: pytest e flake8 só são precisos no CI e no
teu portátil — mantê-los fora da imagem de produção torna-a mais pequena e
com menos superfície de ataque.

---

## 3. `app/` — o código Python (bloco a bloco)

### `config.py`
Tudo vem de variáveis de ambiente com `os.environ.get("VAR", "default")`.
É o princípio **12-factor** (https://12factor.net/config): o mesmo código
corre no portátil (SQLite), no Compose (Postgres) e no CI — só o ambiente
muda. Nunca hardcodes connection strings ou passwords no código.

### `models.py`
- O objeto `db = SQLAlchemy()` vive aqui (e não no `__init__.py`) para evitar
  **imports circulares**: qualquer módulo pode importar modelos sem importar
  a factory.
- `Host.status` tem 3 estados: `unknown` (nunca verificado) → `online`/`offline`.
  O estado `unknown` existe para não disparar alertas falsos no arranque.
- `cascade="all, delete-orphan"` nas relações: apagar um host apaga o seu
  histórico e alertas — sem linhas órfãs na BD.
- `utcnow()` com timezone: `datetime.utcnow()` está deprecated no Python 3.12.

### `__init__.py` — o padrão *app factory*
`create_app(config_overrides)` constrói a app dentro de uma função em vez de
no import. Porquê? **Testabilidade**: cada teste cria uma app isolada com BD
em memória. O gunicorn, o servidor de dev e o worker usam todos a mesma factory.
O `db.create_all()` cria as tabelas ao arrancar — num projeto maior usarias
**migrações** (Alembic/Flask-Migrate); fica como próximo passo.

### `monitor.py` — o coração do sistema
- `ping_host()` chama o binário `ping` do sistema via `subprocess` em vez de
  abrir sockets ICMP em Python — sockets raw exigem privilégios; o binário
  `ping` já traz a capability `CAP_NET_RAW`. Nota os flags diferentes:
  Windows usa `-n 1 -w <ms>`, Linux usa `-c 1 -W <s>` (a tua experiência de
  redes ajuda aqui!).
- A regex `(?:time|tempo)[=<]` apanha o output em inglês E em português
  (Windows PT diz `tempo=13ms`).
- `check_all()` só cria alerta em **transições** (`online→offline` ou
  vice-versa), nunca em `unknown→...` — senão cada arranque geraria spam.
- `run_forever()` embrulha cada ciclo em `try/except`: um ciclo falhado
  (BD em baixo 2 segundos) **não pode matar o worker**. Resiliência básica.
- O bloco `if __name__ == "__main__"` permite `python -m app.monitor` — é
  assim que o container `monitor` arranca.

### `routes.py`
- `/health` não devolve só "ok" — faz `SELECT 1` à BD. Um health check que
  não testa as dependências mente: a app pode estar "up" mas inútil. Este
  endpoint é usado pelo `HEALTHCHECK` do Docker **e** pelo smoke test do CI.
- A API valida input (400), rejeita duplicados (409) e devolve 404 quando
  não encontra — códigos HTTP corretos importam para quem consome a API.

### `run.py`
Duplo papel: `python run.py` (dev: servidor Flask + thread de monitor no
mesmo processo, zero setup) e `gunicorn run:app` (produção: o gunicorn
importa o objeto `app`; a thread é desligada com `ENABLE_MONITOR_THREAD=0`
porque o worker corre noutro container).

### `tests/`
- `conftest.py` cria uma app com `sqlite:///:memory:` — testes rápidos,
  isolados, sem serviços externos. É isto que permite ao CI correr em segundos.
- `test_monitor.py` **nunca faz pings reais**: substitui `subprocess.run` /
  `ping_host` por fakes (`monkeypatch`). Testes determinísticos correm em
  qualquer runner, mesmo sem ICMP. Regra de ouro: testes unitários não tocam
  na rede.

---

## 4. `Dockerfile` — linha a linha

```dockerfile
FROM python:3.12-slim
```
Imagem base oficial. `slim` = Debian mínimo (~150MB vs ~1GB da completa).
Menos pacotes = imagem mais pequena + menos vulnerabilidades.

```dockerfile
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
```
- `PYTHONDONTWRITEBYTECODE`: não gerar ficheiros `.pyc` (lixo na imagem).
- `PYTHONUNBUFFERED`: logs saem imediatamente para stdout → `docker logs`
  mostra-os em tempo real. Em containers, logs vão SEMPRE para stdout/stderr,
  nunca para ficheiros.

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends iputils-ping \
    && rm -rf /var/lib/apt/lists/*
```
Instala o binário `ping` (as imagens slim não o trazem). Os três comandos
estão **na mesma linha RUN** de propósito: cada `RUN` cria uma layer imutável;
se o `rm` fosse noutro `RUN`, a cache do apt ficava "presa" na layer anterior
e a imagem não encolhia. `--no-install-recommends` evita pacotes extra.

```dockerfile
WORKDIR /app
```
Define o diretório de trabalho (cria-o se não existir). Todos os comandos
seguintes correm a partir daqui.

```dockerfile
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
```
**O truque de cache mais importante do Dockerfile.** O Docker reutiliza layers
enquanto os ficheiros de input não mudarem. Ao copiar SÓ o `requirements.txt`
antes do `pip install`, editar código Python não invalida a layer das
dependências — rebuilds passam de minutos para segundos. `--no-cache-dir`
evita guardar os downloads do pip na imagem.

```dockerfile
COPY app/ ./app/
COPY run.py .
```
Agora sim o código (muda muitas vezes → layers no fim). O `.dockerignore`
garante que `.git`, `.env`, testes, etc. nunca entram no build context.

```dockerfile
RUN useradd --create-home appuser && chown -R appuser:appuser /app
USER appuser
```
**Princípio do menor privilégio**: por omissão os containers correm como root;
se a app for comprometida, o atacante é root no container. Criamos um user
sem privilégios e mudamos para ele. (O `ping` continua a funcionar porque o
binário traz a file capability `CAP_NET_RAW`.)

```dockerfile
EXPOSE 5000
```
Documentação: diz "esta app escuta na 5000". NÃO publica a porta — isso é o
`ports:` do Compose ou o `-p` do `docker run`.

```dockerfile
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:5000/health', timeout=2)" || exit 1
```
O próprio Docker testa `/health` a cada 30s; após 3 falhas o container fica
`unhealthy` (visível no `docker ps`, usável por orquestradores para reiniciar).
`start-period=10s` dá tempo ao arranque sem contar falhas. Usa `urllib` do
Python porque a imagem slim não tem `curl`.

```dockerfile
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "--access-logfile", "-", "run:app"]
```
Comando por omissão. O gunicorn é um servidor WSGI de produção (o `app.run()`
do Flask é só para dev — single-threaded, sem hardening). `0.0.0.0` = escutar
em todas as interfaces (obrigatório em containers; `127.0.0.1` só seria
acessível de dentro do próprio container). `--access-logfile -` manda os
access logs para stdout. `run:app` = "importa `run.py`, usa o objeto `app`".
O container `monitor` **substitui** este CMD com `command:` no Compose.

---

## 5. `docker-compose.yml` — linha a linha

```yaml
services:
  db:
    image: postgres:16-alpine
```
Imagem oficial do Postgres, variante Alpine (mais pequena). Versão **fixada**
(16) — nunca `latest` para bases de dados.

```yaml
    environment:
      POSTGRES_DB: ${POSTGRES_DB:-monitor}
```
`${VAR:-default}`: o Compose lê o `.env` (ou o teu shell) e usa o default se
a variável não existir. O `.env` real está no `.gitignore` — **segredos nunca
vão para o git**; o `.env.example` documenta o que existe.

```yaml
    volumes:
      - pgdata:/var/lib/postgresql/data
```
**Volume nomeado**: containers são efémeros — sem isto, `docker compose down`
apagava a base de dados. O volume vive fora do ciclo de vida do container.

```yaml
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ... -d ..."]
      interval: 5s
      timeout: 3s
      retries: 5
```
`pg_isready` devolve 0 quando o Postgres aceita ligações. Isto alimenta o
`depends_on ... condition: service_healthy` dos outros serviços.

```yaml
  web:
    build: .
    image: network-status-monitor:local
    ports:
      - "${WEB_PORT:-5000}:5000"
```
`build: .` constrói a partir do Dockerfile local; `image:` dá-lhe um nome (e
permite ao serviço `monitor` **reutilizar** a mesma imagem em vez de fazer
build duas vezes). `ports: "5000:5000"` = porta do host : porta do container.

```yaml
    environment:
      DATABASE_URL: postgresql+psycopg2://...@db:5432/...
```
Repara no hostname **`db`** — dentro da rede que o Compose cria, cada serviço
é resolvido por DNS pelo seu nome. Não há IPs hardcoded (isto vai soar-te
familiar, vindo de redes: é service discovery básico).

```yaml
    depends_on:
      db:
        condition: service_healthy
```
Sem a condição, o `web` arrancava assim que o *processo* do Postgres existisse
— mas antes de ele aceitar ligações → crash no arranque. Com `service_healthy`,
espera pelo healthcheck. (Um clássico dos race conditions em Compose.)

```yaml
  monitor:
    build: .
    image: network-status-monitor:local
    command: ["python", "-m", "app.monitor"]
```
**Mesma imagem, comando diferente** — o `command:` substitui o `CMD` do
Dockerfile. Um artefacto, dois papéis.

```yaml
    healthcheck:
      disable: true
```
O `HEALTHCHECK` da imagem testa HTTP, mas este worker não tem servidor HTTP —
sem isto ficaria permanentemente `unhealthy`.

```yaml
    restart: unless-stopped
```
(Em todos os serviços) Se o processo morrer, o Docker reinicia-o — exceto se
TU o paraste. Self-healing barato.

```yaml
volumes:
  pgdata:
```
Declara o volume nomeado usado pelo `db`.

---

## 6. `.github/workflows/ci-cd.yml` — linha a linha

```yaml
on:
  push:
    branches: [main]
  pull_request:
    branches: [main]
```
O pipeline corre em pushes para `main` e em PRs contra `main`. Nos PRs valida
sem publicar; no push a `main` publica e (opcionalmente) faz deploy.

```yaml
env:
  IMAGE_NAME: ghcr.io/${{ github.repository }}
```
`${{ ... }}` é a sintaxe de expressões do Actions. `github.repository` =
`vieirag3700/network-status-monitor`, que por acaso é exatamente o nome de
imagem no GitHub Container Registry (tem de ser minúsculas — o teu é).

### Job `lint`
```yaml
    runs-on: ubuntu-latest
```
Cada job corre numa VM Ubuntu limpa e descartável. Por isso cada job repete o
`checkout` e o setup — jobs **não partilham estado**.

```yaml
      - uses: actions/checkout@v4
```
`uses:` puxa uma *action* reutilizável do marketplace; esta clona o repo.
`@v4` fixa a versão (outra vez: reproducibilidade).

O flake8 apanha erros de estilo e bugs comuns (imports não usados, variáveis
indefinidas). Falhou o lint → o pipeline pára aqui. **Fail fast**: o feedback
mais barato primeiro.

### Job `test`
```yaml
    needs: lint
```
`needs` desenha o grafo do pipeline: `test` só corre se `lint` passou.

```yaml
        with:
          python-version: "3.12"
          cache: pip
```
Cacheia os pacotes pip entre execuções → pipelines mais rápidos.

`pytest --cov=app --cov-report=term-missing` corre os testes e mostra que
linhas não estão cobertas.

### Job `build`
```yaml
    permissions:
      contents: read
      packages: write
```
O `GITHUB_TOKEN` automático nasce com permissões mínimas; pedimos
explicitamente `packages: write` para poder fazer push ao GHCR. Menor
privilégio, outra vez.

```yaml
      - uses: docker/setup-buildx-action@v3
```
Buildx = builder moderno do Docker, necessário para cache remota (`type=gha`).

```yaml
        with:
          context: .
          load: true
          tags: ${{ env.IMAGE_NAME }}:ci
          cache-from: type=gha
          cache-to: type=gha,mode=max
```
Constrói a imagem e carrega-a no daemon local (`load: true`) **sem publicar**.
`cache-from/to: type=gha` guarda as layers na cache do GitHub Actions — o
próximo build só reconstrói o que mudou.

```yaml
      - name: Smoke test ...
        run: |
          docker run -d --name smoke -p 5000:5000 -e DATABASE_URL=sqlite:////tmp/smoke.db ...
          for i in $(seq 1 10); do
            if curl -fsS http://localhost:5000/health; then exit 0; fi
            sleep 2
          done
```
**Smoke test**: arranca o container real e verifica que responde no `/health`
(com retry, porque o arranque demora uns segundos). Os testes unitários provam
que o código funciona; o smoke test prova que a **imagem** funciona — são
falhas diferentes (dependência em falta na imagem, CMD errado, porta errada...).
Usa SQLite para não precisar de Postgres neste passo.

```yaml
      - name: Log in to GitHub Container Registry
        if: github.event_name == 'push' && github.ref == 'refs/heads/main'
        ...
          password: ${{ secrets.GITHUB_TOKEN }}
```
O `if:` faz o gating: PRs param no smoke test; só pushes a `main` publicam.
`GITHUB_TOKEN` é injetado automaticamente — zero configuração de segredos
para publicar no registry do próprio GitHub.

```yaml
          tags: |
            ${{ env.IMAGE_NAME }}:latest
            ${{ env.IMAGE_NAME }}:${{ github.sha }}
```
Duas tags: `latest` (conveniência) e o **SHA do commit** (imutável — sabes
sempre exatamente que código está em cada imagem, e podes fazer rollback
para qualquer SHA).

### Job `deploy`
```yaml
    if: ... && vars.DEPLOY_ENABLED == 'true'
    environment: production
```
Desligado por omissão — só corre se criares a *repository variable*
`DEPLOY_ENABLED=true` e os secrets `DEPLOY_HOST`/`DEPLOY_USER`/`DEPLOY_SSH_KEY`.
`environment: production` permite exigir aprovação manual nas settings do repo
(um "gate" humano antes de produção). O deploy em si é o padrão mais simples
que existe: SSH ao servidor → `docker compose pull` → `docker compose up -d`
(o Compose só recria containers cuja imagem mudou).

---

## 7. Comandos úteis para explorar

```bash
docker compose up --build          # arrancar tudo
docker compose ps                  # estado (repara no "healthy")
docker compose logs -f monitor     # ver o worker a fazer pings
docker compose exec db psql -U monitor -d monitor   # entrar no Postgres
#   \dt                            # listar tabelas
#   SELECT * FROM alerts;          # ver alertas
docker compose down                # parar (dados sobrevivem no volume)
docker compose down -v             # parar E apagar o volume (reset total)
docker image ls network-status-monitor   # ver a imagem construída
docker history network-status-monitor:local  # ver as layers (compara com o Dockerfile!)
```

**Experiência que deves fazer:** adiciona um host inexistente (ex.
`10.255.255.1`), espera 2 ciclos, e vê o alerta aparecer no dashboard e no
`docker compose logs monitor`. Depois desliga o Wi-Fi e vê tudo ir a offline.

## 8. Troubleshooting

- **Todos os hosts offline dentro do Docker** → o `ping` precisa de
  `CAP_NET_RAW`; o Docker dá-a por omissão, mas se a removeste
  (`cap_drop: ALL`), volta a adicioná-la (`cap_add: [NET_RAW]`).
- **`web` reinicia em loop no arranque** → confirma que o healthcheck do `db`
  passa (`docker compose ps`); normalmente é password errada no `.env`.
- **Ping falha no Windows nativo com host down mas retorna 0** → o ping do
  Windows às vezes devolve 0 com "Host de destino inacessível"; dentro do
  Docker (Linux) o comportamento é o correto.

## 9. Próximos passos (roadmap de estudo)

1. **Migrações** — substitui `db.create_all()` por Flask-Migrate/Alembic.
2. **Métricas** — expõe `/metrics` em formato Prometheus e liga um Grafana
   no Compose (encaixa perfeitamente no teu perfil de redes).
3. **Kubernetes** — converte o Compose em manifests (Deployment para o web,
   Deployment para o worker, StatefulSet para o Postgres) e corre em kind/minikube.
4. **Scan de segurança no CI** — adiciona um job com Trivy a analisar a imagem.
5. **Deploy real** — uma VM barata (ou uma VM no teu Hyper-V!), ativa o job
   `deploy` e vê o CD completo a funcionar.

---

## 10. Como apresentar este projeto numa entrevista DevOps

Ver a secção "What I learned" do README para o resumo em inglês. Estratégia:

1. **Começa pelo pipeline, não pela app.** "A aplicação é um monitor de rede
   em Flask, mas o foco do projeto foi o ciclo completo: cada commit passa
   por lint, testes, build da imagem, smoke test, publicação no registry e
   deploy — sem intervenção manual."
2. **Usa o teu background como diferencial.** Vens de redes: explica o
   healthcheck do Postgres, o DNS interno do Compose, o `CAP_NET_RAW` do
   ping. Poucos juniores de DevOps sabem redes a sério — tu sabes.
3. **Mostra trade-offs, não perfeição.** Ex.: "Usei `db.create_all()` em vez
   de migrações porque o âmbito era o pipeline; sei que o próximo passo é
   Alembic." Saber o que ficou de fora vale mais do que fingir que está tudo.
4. **Tem uma demo pronta**: `docker compose up` + desligar um host ao vivo
   + mostrar o pipeline verde no GitHub e a imagem no GHCR.
5. **Perguntas prováveis** (prepara respostas):
   - Porquê separar o worker do web? (gunicorn workers → pings duplicados)
   - Porquê `COPY requirements.txt` antes do código? (cache de layers)
   - O que faz o smoke test que os testes unitários não fazem? (valida a imagem)
   - Como farias rollback? (redeploy da tag SHA anterior)
   - Como escalarias para 10.000 hosts? (fila de trabalho, vários workers,
     particionar hosts — não precisas de ter feito, precisas de saber discutir)

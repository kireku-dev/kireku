<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img src="assets/logo.svg" alt="kireku" width="320">
  </picture>
</p>

# kireku

`kireku` es la CLI de desarrollo compartida por los proyectos de Kireku. Su primer uso es
compartir los archivos `.env` de desarrollo de un proyecto sin pasarlos de mano en mano: cada
archivo vive como un secreto en Google Secret Manager y se descarga o se sube con un solo
comando.

```sh
kireku env pull
```

La CLI no guarda credenciales. Cada llamada usa el inicio de sesión de `gcloud` de la persona
que la ejecuta, y quién puede leer o escribir cada secreto lo decide IAM de Google Cloud.

Su segundo uso es saber qué cambió en un proyecto para no hacer de más: `kireku changes` dice
qué áreas (backend, frontend, infraestructura...) tocó un cambio, para que CI/CD salte los
trabajos y despliegues que no hacen falta, y `kireku test` corre solo las pruebas de los
dominios afectados. Ver [Detección de cambios y pruebas afectadas](#detección-de-cambios-y-pruebas-afectadas).

## Requisitos

- Python 3.12 o superior (lo instala `uv` si hace falta).
- [uv](https://docs.astral.sh/uv/) o [pipx](https://pipx.pypa.io/), para instalarla (ver [Instalación](#instalación)).
- La [CLI de Google Cloud](https://cloud.google.com/sdk/docs/install) (`gcloud`), con una sesión
  personal iniciada (`gcloud auth login`) y acceso a Secret Manager en el proyecto de GCP que
  corresponda: lectura de los secretos para `env pull` y escritura para `env push`. Si `gcloud`
  no está en el `PATH`, `kireku` también lo busca en `~/google-cloud-sdk/bin/gcloud`.
  Solo lo necesitan `env pull`, `env push` y `doctor`.
- `git`, para `kireku changes` y `kireku test`.

## Instalación

kireku es una herramienta interna, pero el repositorio es público y no contiene secretos: no
guarda credenciales ni valores de los `.env`. Instalarla no da acceso a nada; el acceso a cada
secreto lo decide IAM de Google Cloud con tu propia cuenta.

### 1. Instalar uv

kireku se instala con [uv](https://docs.astral.sh/uv/), que también se encarga de Python.

| Sistema | Comando |
|---|---|
| Arch Linux | `sudo pacman -S uv` |
| macOS (Homebrew) | `brew install uv` |
| Linux o macOS (instalador oficial) | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| Windows | `winget install --id=astral-sh.uv -e` (para `kireku test` se recomienda WSL, porque corre los comandos con `sh`) |

### 2. Instalar kireku

Siempre con una etiqueta de versión fija:

```sh
uv tool install git+https://github.com/kireku-dev/kireku@v0.3.0
uv tool update-shell   # una sola vez: agrega ~/.local/bin al PATH; abre otra terminal después
```

### 3. Comprobar

```sh
kireku --version   # kireku 0.3.0
kireku doctor      # revisa que gcloud esté instalado y con una sesión iniciada
```

`kireku doctor` solo hace falta para `env pull` y `env push`. Si marca `FAIL`, sigue el mensaje:
instala la [CLI de Google Cloud](https://cloud.google.com/sdk/docs/install) y ejecuta
`gcloud auth login` con tu cuenta personal. Para leer o subir los `.env` de un proyecto, pide
acceso a Secret Manager en su proyecto de GCP a quien lo administra.

### Actualizar y desinstalar

```sh
uv tool install --force git+https://github.com/kireku-dev/kireku@v0.4.0   # la etiqueta nueva
uv tool uninstall kireku
```

Las versiones publicadas están en [Releases y etiquetas](https://github.com/kireku-dev/kireku/tags).

### Sin uv

Con [pipx](https://pipx.pypa.io/) (en Arch: `sudo pacman -S python-pipx`):

```sh
pipx install git+https://github.com/kireku-dev/kireku@v0.3.0
```

Desde un clon local, para desarrollar kireku: `uv tool install --editable .`

### Usarla en un proyecto sin instalarla

Un proyecto puede fijar la versión en un script propio, para que su CI y sus hooks no dependan de
lo que cada persona tenga instalado. Por ejemplo, `scripts/kireku`:

```sh
#!/usr/bin/env sh
set -eu
KIREKU_VERSION=0.3.0
SOURCE="git+https://github.com/kireku-dev/kireku@v${KIREKU_VERSION}"
if command -v kireku >/dev/null 2>&1 && [ "$(kireku --version)" = "kireku ${KIREKU_VERSION}" ]; then
  exec kireku "$@"
fi
if command -v uvx >/dev/null 2>&1; then
  exec uvx --quiet --from "$SOURCE" kireku "$@"
fi
venv="${XDG_CACHE_HOME:-$HOME/.cache}/kireku/${KIREKU_VERSION}"
[ -x "$venv/bin/kireku" ] || { python3 -m venv "$venv" && "$venv/bin/pip" install --quiet "$SOURCE"; }
exec "$venv/bin/kireku" "$@"
```

En GitHub Actions basta con `pipx install git+https://github.com/kireku-dev/kireku@v0.3.0`
(ver [En GitHub Actions](#en-github-actions)).

## El archivo `.kireku.json`

Cada proyecto declara en la raíz un `.kireku.json`. Para compartir archivos `.env`, lista cuáles:

```json
{
  "project": "mi-proyecto",
  "gcp_project": "mi-proyecto-gcp",
  "env": ["app/.env", "services/worker/.env"]
}
```

| Clave         | Obligatoria | Significado |
|---------------|-------------|-------------|
| `env`         | Para `env pull` y `env push` | Lista no vacía de rutas de archivos `.env`, relativas a la carpeta del `.kireku.json`. |
| `project`     | No          | Nombre del proyecto, usado para nombrar los secretos. Si falta, se toma del nombre del repositorio del remoto `origin` (`Org/mi-proyecto.git` da `mi-proyecto`). No puede contener `--`. |
| `gcp_project` | No          | Proyecto de GCP donde viven los secretos. Si falta, se usa el proyecto compartido `kireku-envs`, o el que indique la variable de entorno `KIREKU_ENVS_PROJECT`. |

Las secciones `changes` y `test`, opcionales, se describen en
[Detección de cambios y pruebas afectadas](#detección-de-cambios-y-pruebas-afectadas).

`kireku` busca el `.kireku.json` en la carpeta actual y, si no lo encuentra, en las carpetas
superiores, así que los comandos funcionan desde cualquier subcarpeta del proyecto.

### Nombres de los secretos

- Con `gcp_project`: `kireku-<project>-<ruta>`, donde `<ruta>` es la ruta en minúsculas con
  cualquier otro carácter convertido en `-`. Por ejemplo, `app/.env` del proyecto `tienda` es
  `kireku-tienda-app-env`. Si dos rutas dan el mismo nombre (`app/.env` y `app.env`), `kireku`
  se niega a continuar y pide renombrar una.
- Sin `gcp_project`, en el proyecto compartido: `<project>--<ruta>-<hash>`, donde `<hash>` son
  los primeros 6 caracteres del SHA-256 de la ruta, para que rutas parecidas no choquen.

Los nombres se recortan para no pasar de 255 caracteres, el máximo de Secret Manager. Los
secretos que crea `kireku` llevan la etiqueta `managed-by=kireku-cli`.

## Comandos

| Comando | Qué hace |
|---------|----------|
| `kireku env pull [--force] [archivo...]` | Escribe los `.env` del proyecto desde Secret Manager. |
| `kireku env push [--force] [archivo...]` | Sube los `.env` del proyecto a Secret Manager (necesita permiso de escritura). |
| `kireku doctor` | Revisa que `gcloud` esté instalado y que haya una cuenta con sesión iniciada. |
| `kireku changes [--base REF] [--format text\|json\|github] [--config RUTA]` | Dice qué áreas cambiaron desde la base. |
| `kireku test <suite> [--base REF] [--all] [--dry-run] [--config RUTA]` | Corre solo las pruebas de los dominios afectados. |
| `kireku --help` | Muestra la ayuda. |
| `kireku --version` | Muestra la versión instalada. |

Sin archivos, `env pull` y `env push` trabajan con todos los de `.kireku.json`; con archivos,
solo con esos, que deben estar en la lista.

### `env pull`

- Crea las carpetas que falten y escribe cada archivo con permisos `600` (solo su dueño puede
  leerlo y escribirlo). Escribe primero en un archivo temporal, así que un fallo nunca deja un
  archivo a medias.
- Si la copia local es distinta de la de Secret Manager:
  - en una terminal, muestra las diferencias como un conflicto de git y pregunta:
    `[f]` sobrescribir con Secret Manager, `[k]` conservar la copia local o `[a]` cancelar;
  - sin terminal (por ejemplo, en un script), conserva la copia local y lo reporta como error;
  - con `--force`, sobrescribe sin preguntar.
- Si no puede leer un secreto (no existe o no hay acceso), lo reporta y sigue con los demás.

### `env push`

- Si un archivo local no existe, lo reporta y sigue con los demás.
- Si Secret Manager ya tiene el mismo contenido, no sube nada.
- Si tiene una versión distinta, pregunta en una terminal (`[p]` subir la local, `[s]` omitir,
  `[a]` cancelar), la conserva sin terminal, o la reemplaza con `--force`.
- Si el secreto no existe, lo crea; si no se puede leer pero sí escribir, agrega una versión.

### Códigos de salida

- `0`: todo salió bien.
- `1`: algún archivo falló, se canceló la operación, o hay un problema de configuración (falta
  `.kireku.json`, JSON inválido, falta `gcloud` o no hay sesión iniciada).
- `2`: el comando o sus opciones no son válidos, o la suite pedida a `kireku test` no existe.
- `kireku test` termina con el código de salida del comando de pruebas que ejecutó.

### Variables de entorno

- `KIREKU_ENVS_PROJECT`: proyecto de GCP compartido para los proyectos sin `gcp_project`.
- `KIREKU_INTERACTIVE`: `1` o `0` fuerza o desactiva las preguntas ante un conflicto. Por
  defecto, solo se pregunta cuando hay una terminal.
- `GITHUB_OUTPUT`: archivo donde `kireku changes --format github` agrega las salidas del paso.
  GitHub Actions lo define en cada paso.
- `KIREKU_LOGO`: `1` o `0` fuerza o quita el logo encima de `kireku --help`. Por defecto sale solo
  cuando lo lee una persona en una terminal con espacio suficiente. `NO_COLOR` lo muestra sin color.

## Detección de cambios y pruebas afectadas

Dos secciones opcionales del `.kireku.json` describen cómo está organizado el proyecto. Este es
el ejemplo completo:

```json
{
  "changes": {
    "base": "main",
    "ignore": ["docs/**", "odd/**", "**/*.md"],
    "all_when": [".github/**", ".kireku.json", "Makefile", "docker-compose.yml", "scripts/**"],
    "areas": {
      "backend": ["backend/**", "contracts/**"],
      "frontend": ["frontend/**", "contracts/**"],
      "infra": ["infra/**"]
    }
  },
  "test": {
    "backend": {
      "domains": "backend/src/ferreteria",
      "imports": {"language": "python", "package": "ferreteria"},
      "tests": ["backend/tests/unit/{domain}", "backend/tests/integration/{domain}"],
      "always": ["backend/tests/architecture"],
      "all_when": [
        "backend/src/ferreteria/kernel/**",
        "backend/src/ferreteria/*.py",
        "backend/migrations/**",
        "backend/pyproject.toml",
        "backend/uv.lock",
        "backend/tests/conftest.py"
      ],
      "strip": "backend/",
      "run": "make test-api ARGS=\"{tests}\"",
      "run_all": "make test-api"
    },
    "frontend": {
      "domains": "frontend/src/modules",
      "tests": ["frontend/src/modules/{domain}"],
      "all_when": [
        "frontend/src/kernel/**",
        "frontend/src/shared/**",
        "frontend/package.json",
        "frontend/pnpm-lock.yaml",
        "frontend/*.ts"
      ],
      "strip": "frontend/",
      "run": "make test-web ARGS=\"{tests}\"",
      "run_all": "make test-web"
    }
  }
}
```

Todas las rutas son relativas a la carpeta del `.kireku.json` y usan `/`. Una clave que no
existe en las tablas siguientes es un error, para que un nombre mal escrito no pase inadvertido.

### Patrones

- `**` atraviesa carpetas: `docs/**` es todo lo que hay dentro de `docs`, y `**/*.md` es
  cualquier `.md`, también en la raíz.
- `*` y `?` no atraviesan carpetas: `frontend/*.ts` es `frontend/vite.config.ts`, pero no
  `frontend/src/main.ts`.
- Un patrón que coincide con una carpeta coincide con todo lo que contiene: `infra` y `infra/`
  equivalen a `infra/**`.

### Sección `changes`

| Clave      | Por defecto | Significado |
|------------|-------------|-------------|
| `base`     | `"main"`    | Rama contra la que se compara cuando no se pasa `--base`. |
| `ignore`   | `[]`        | Archivos que no cuentan como cambio, por ejemplo la documentación. Se descartan primero. |
| `all_when` | `[]`        | Si cambia uno de estos archivos, cambian todas las áreas y `kireku test` corre todas las pruebas. |
| `areas`    | (obligatoria para `kireku changes`) | Nombre de cada área y sus patrones. Un archivo cuenta para todas las áreas cuyos patrones coinciden; `contracts/**` del ejemplo cambia `backend` y `frontend`. Los nombres solo usan letras, dígitos, `_` y `-`. |

Los archivos cambiados son los que muestra `git diff --name-only --no-renames <base>` (lo
confirmado y lo que aún no se confirma, con los dos lados de cada renombre) más los archivos sin
seguimiento que git no ignora. La base es, por defecto, el punto donde `HEAD` se separó de
`origin/<base>` (`git merge-base`), o de `<base>` si no hay `origin`; `--base REF` la reemplaza
por un commit concreto. Si la base no existe (por ejemplo, el `before` de GitHub para una rama
nueva, que es todo ceros), `kireku` lo avisa y trata todo como cambiado.

### Sección `test`

Cada clave de `test` es una suite, con estas claves:

| Clave      | Obligatoria | Significado |
|------------|-------------|-------------|
| `domains`  | Sí          | Carpeta cuyas subcarpetas directas son los dominios. Se omiten las que empiezan con `.` o `_`, como `__pycache__`. |
| `tests`    | Sí          | Rutas de las pruebas de un dominio; cada una lleva `{domain}`. |
| `run`      | Sí          | Comando que corre las pruebas elegidas; `{tests}` se reemplaza por sus rutas separadas por espacios. |
| `run_all`  | Sí          | Comando que corre todas las pruebas de la suite. |
| `imports`  | No          | `{"language": "python", "package": "<paquete>"}`: calcula qué dominios importan a cuáles. |
| `always`   | No          | Rutas que se agregan siempre que se corre alguna prueba, por ejemplo las de arquitectura. |
| `all_when` | No          | Si cambia uno de estos archivos, se corre `run_all`. |
| `strip`    | No          | Prefijo que se quita de cada ruta antes de ponerla en `{tests}`, para comandos que corren dentro de una subcarpeta (como un contenedor montado en `backend/`). |

Un dominio está afectado cuando cambia un archivo dentro de su carpeta o dentro de una de sus
rutas de `tests`. Con `imports`, `kireku` lee con `ast` cada archivo `.py` de los dominios: el
dominio A depende de B cuando un archivo de A importa `<paquete>.B`, algo dentro de él, o hace
`from <paquete> import B` (también con imports relativos). Cuando cambia el código de un dominio,
también quedan afectados, de forma transitiva, los dominios que lo importan. Un cambio solo en
las pruebas de un dominio no afecta a los que lo importan. Los archivos sueltos de la carpeta
`domains` (como `main.py`) no pertenecen a ningún dominio: si deben correr todo, van en
`all_when`.

### `kireku changes`

```console
$ kireku changes --base main
base: 4c934e9... (--base main)
  backend   changed    backend/src/ferreteria/identity/model.py
  frontend  unchanged
  infra     unchanged
```

- `--format text` (por defecto): cada área con `changed` o `unchanged` y el motivo.
- `--format json`: `{"areas": {"backend": true, ...}, "files": [...], "all": false}`, donde
  `files` son los archivos cambiados sin los ignorados y `all` indica si todo cuenta como
  cambiado.
- `--format github`: agrega `backend=true`, `frontend=false`... al archivo de `$GITHUB_OUTPUT` e
  imprime el texto.

### `kireku test <suite>`

```console
$ kireku test backend
backend: affected domains since 4c934e9... (merge base with origin/main)
  identity  changed
  sales     imports identity
run: make test-api ARGS="tests/unit/identity tests/integration/identity tests/unit/sales tests/architecture"
```

- Arma las rutas de prueba de los dominios afectados, conserva solo las que existen, les quita
  `strip`, agrega `always` y corre `run` en un shell desde la carpeta del proyecto. Termina con
  el código de salida de ese comando.
- Con `--all`, o si cambió un archivo de `all_when` (de la suite o de `changes`), o si la base no
  existe, corre `run_all`.
- Si no hay dominios afectados, dice que no hacen falta pruebas y termina con `0`.
- `--dry-run` imprime el comando sin ejecutarlo.
- Una suite que no existe termina con `2` y la lista de suites.

### `--config`

`kireku changes` y `kireku test` aceptan `--config RUTA` para leer otro archivo en lugar del
`.kireku.json`, sin tocar el proyecto. Con `--config`, las rutas del archivo son relativas a la
carpeta actual.

### En GitHub Actions

Un trabajo calcula las áreas y los demás dependen de él. En un *pull request* se compara con la
base del PR y se corren solo las pruebas afectadas; en un *push* a `main` se compara con el commit
anterior y se corre todo antes de desplegar:

```yaml
jobs:
  changes:
    runs-on: ubuntu-latest
    outputs:
      backend: ${{ steps.changes.outputs.backend }}
      frontend: ${{ steps.changes.outputs.frontend }}
    steps:
      - uses: actions/checkout@v5
        with:
          fetch-depth: 0 # la base tiene que estar en el clon
      - uses: astral-sh/setup-uv@v6
      - run: uv tool install git+https://github.com/kireku-dev/kireku@v0.3.0
      - id: changes
        run: kireku changes --base ${{ github.event.pull_request.base.sha || github.event.before }} --format github

  backend:
    needs: changes
    if: needs.changes.outputs.backend == 'true'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
        with:
          fetch-depth: 0
      - uses: astral-sh/setup-uv@v6
      - run: uv tool install git+https://github.com/kireku-dev/kireku@v0.3.0
      - if: github.event_name == 'pull_request'
        run: kireku test backend --base ${{ github.event.pull_request.base.sha }}
      - if: github.event_name != 'pull_request'
        run: kireku test backend --all
```

Un despliegue usa las mismas salidas: el trabajo que despliega el backend lleva
`if: needs.changes.outputs.backend == 'true'`, así que un cambio solo del frontend no lo vuelve a
desplegar, y al revés. Si un trabajo obligatorio para fusionar se salta, GitHub lo cuenta como
exitoso.

### Antes de cada *push*

Un *hook* `pre-push` corre solo las pruebas afectadas desde que la rama se separó de
`origin/main`. Con [lefthook](https://lefthook.dev):

```yaml
pre-push:
  parallel: true
  jobs:
    - name: backend
      run: kireku test backend
    - name: frontend
      run: kireku test frontend
```

O directamente en `.git/hooks/pre-push`:

```sh
#!/bin/sh
kireku test backend && kireku test frontend
```

## Desarrollo

La CLI usa solo la biblioteca estándar de Python. Las pruebas, el linter y el verificador de
tipos se ejecutan con `uv`; si no lo tienes instalado, puedes usar Docker:

```sh
docker run --rm -v "$PWD:/app" -w /app -u "$(id -u):$(id -g)" \
  -e HOME=/tmp -e UV_CACHE_DIR=/tmp/uv-cache \
  ghcr.io/astral-sh/uv:python3.14-bookworm-slim \
  sh -c "uv sync && uv run pytest && uv run ruff check && uv run ruff format --check && uv run mypy src tests"
```

El código sigue puertos y adaptadores: los servicios (`EnvService`, `DoctorService`) dependen
del puerto `SecretStore`, `GcloudSecretStore` lo implementa llamando a `gcloud` mediante un
ejecutor de comandos inyectado, y las clases concretas se eligen solo en `cli.py`. Del mismo modo,
`ChangesService` y `SuiteService` dependen del puerto `ChangeSource`, que `GitChangeSource`
implementa con `git`, y corren las pruebas con un ejecutor que comparte la terminal. Las pruebas
inyectan dobles en memoria y nunca ejecutan `gcloud` ni `git`.

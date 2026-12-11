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

## Requisitos

- Python 3.12 o superior (lo instala `uv` si hace falta).
- [uv](https://docs.astral.sh/uv/).
- La [CLI de Google Cloud](https://cloud.google.com/sdk/docs/install) (`gcloud`), con una sesión
  personal iniciada (`gcloud auth login`) y acceso a Secret Manager en el proyecto de GCP que
  corresponda: lectura de los secretos para `env pull` y escritura para `env push`. Si `gcloud`
  no está en el `PATH`, `kireku` también lo busca en `~/google-cloud-sdk/bin/gcloud`.

## Instalación

Desde el repositorio (reemplaza la URL por la del repositorio real):

```sh
uv tool install git+https://example.com/kireku/kireku.git
```

O desde un clon local:

```sh
uv tool install .
```

Para actualizar, vuelve a ejecutar el mismo comando con `--force`. Para comprobar que la máquina
está lista:

```sh
kireku doctor
```

## El archivo `.kireku.json`

Cada proyecto declara en la raíz un `.kireku.json` con los archivos `.env` que comparte:

```json
{
  "project": "mi-proyecto",
  "gcp_project": "mi-proyecto-gcp",
  "env": ["app/.env", "services/worker/.env"]
}
```

| Clave         | Obligatoria | Significado |
|---------------|-------------|-------------|
| `env`         | Sí          | Lista no vacía de rutas de archivos `.env`, relativas a la carpeta del `.kireku.json`. |
| `project`     | No          | Nombre del proyecto, usado para nombrar los secretos. Si falta, se toma del nombre del repositorio del remoto `origin` (`Org/mi-proyecto.git` da `mi-proyecto`). No puede contener `--`. |
| `gcp_project` | No          | Proyecto de GCP donde viven los secretos. Si falta, se usa el proyecto compartido `kireku-envs`, o el que indique la variable de entorno `KIREKU_ENVS_PROJECT`. |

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
- `2`: el comando o sus opciones no son válidos.

### Variables de entorno

- `KIREKU_ENVS_PROJECT`: proyecto de GCP compartido para los proyectos sin `gcp_project`.
- `KIREKU_INTERACTIVE`: `1` o `0` fuerza o desactiva las preguntas ante un conflicto. Por
  defecto, solo se pregunta cuando hay una terminal.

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
ejecutor de comandos inyectado, y las clases concretas se eligen solo en `cli.py`. Las pruebas
inyectan dobles en memoria y nunca ejecutan `gcloud`.

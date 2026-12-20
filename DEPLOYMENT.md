# Despliegue del sitio

El sitio `https://scavengr.jsonrivera.dev/` tiene dos partes:

| Ruta | Contenido | Fuente |
| --- | --- | --- |
| `/` | Página de inicio | `index.html` y sus capturas en `assets/` |
| `/install.sh`, `/install.ps1`, `/SHA256SUMS` | Los instaladores y su huella SHA-256 | `install/`; la huella la calcula el workflow al publicar |
| `/docs/` | Documentación (guías, referencia de la API, CHANGELOG) | `docs/` y `mkdocs.yml`, con MkDocs y el tema Material |

La referencia de la API se genera desde los docstrings de `scavengr/` con mkdocstrings, así que cambiar un docstring también cambia el sitio.

## Cómo se publica

Lo publica el workflow `.github/workflows/docs.yml`, sin rama `gh-pages`:

- **En cada PR:** arma el sitio con `mkdocs build --strict`. Cualquier aviso (un enlace roto, un docstring que no coincide con la firma) hace fallar el job `docs`. No publica nada.
- **En cada push a `main`:** arma el sitio igual, copia `index.html`, la carpeta `assets/` y los instaladores de `install/` a la raíz, escribe `SHA256SUMS` con la huella de cada instalador y lo despliega a GitHub Pages con `actions/deploy-pages`.
- **Manual:** desde la pestaña Actions con "Run workflow". Solo despliega si se lanza sobre `main`.

Configuración de GitHub Pages en Settings → Pages:

- **Source:** GitHub Actions.
- **Custom domain:** `scavengr.jsonrivera.dev`, con "Enforce HTTPS".

El DNS de `jsonrivera.dev` está en Cloudflare: `scavengr` es un CNAME a `jasrockr.github.io` en modo "DNS only". Con el proxy de Cloudflare activo, GitHub no puede emitir el certificado.

Con Source en GitHub Actions, el dominio vive solo en la configuración de Pages; el repositorio no lleva archivo `CNAME`.

## Probar en local

```bash
pip install -e ".[docs]"
mkdocs serve                  # documentación en http://127.0.0.1:8000
mkdocs build --strict         # el mismo chequeo que el CI
```

Para ver el sitio completo, con la página de inicio en `/` y la documentación en `/docs/`:

```bash
mkdocs build --strict --site-dir _site/docs
cp index.html _site/ && cp -r assets _site/    # PowerShell: Copy-Item index.html, assets _site/ -Recurse
cp install/install.sh install/install.ps1 _site/    # PowerShell: Copy-Item install/install.* _site/
python -m http.server 8000 --directory _site
```

## Avisos conocidos

- **Material for MkDocs llega al fin de su vida el 5 de mayo de 2027.** Hasta esa fecha recibe correcciones críticas y de seguridad; su sucesor es Zensical, del mismo equipo. El build lo recuerda en cada ejecución (se silencia con `NO_MKDOCS_2_WARNING=1`).
- **La documentación consulta la API pública de GitHub.** El recuadro del repositorio de Material (`repo_url` en `mkdocs.yml`) pide `api.github.com/repos/JasRockr/Scavengr` y `.../releases/latest` desde el navegador de quien visita, para mostrar estrellas, forks y la última versión: esa persona le pasa su IP a GitHub. Es la única petición a un tercero del sitio (la página de inicio no hace ninguna) y se decidió mantenerla, como hace la mayoría de los proyectos de código abierto; la portada de la documentación lo dice. Quitarla es borrar `repo_url`. Mientras no haya una GitHub Release, `releases/latest` responde 404 en la consola del navegador; desaparece con la primera.
- **Mermaid está configurado, pero ninguna página lo usa.** Material lo descarga desde `unpkg.com` solo en una página con un bloque `mermaid`, y eso le pasa la IP de quien visita a un tercero. Por eso el diagrama de la portada va en texto (su código Mermaid queda comentado en `docs/index.md`, como respaldo). Antes de usar Mermaid en una página, decide si vale esa petición; `tests/unit/test_docs_sin_terceros.py` lo impide en la portada.

## Si algo falla

- **El job `docs` falla en un PR:** corre `mkdocs build --strict` en local. El mensaje dice el archivo y la línea.
- **El despliegue falla con un error de permisos o de entorno:** revisa que Settings → Pages tenga Source en GitHub Actions y que el entorno `github-pages` permita desplegar desde `main`.
- **El dominio deja de responder:** revisa el CNAME en Cloudflare y el estado del dominio en Settings → Pages. Si el certificado venció, quita y vuelve a guardar el dominio.

## Releases

PyPI recibe las versiones desde GitHub Actions, con [Trusted Publishing](https://docs.pypi.org/trusted-publishers/): el workflow `.github/workflows/publish.yml` se identifica ante PyPI con un token OIDC de corta vida, así que no hay contraseñas ni tokens de PyPI guardados en ningún lado. Nadie publica desde su equipo.

Cómo se publica una versión (por ejemplo, la `v0.0.5`):

1. El CHANGELOG tiene la sección de la versión con su fecha, y ese cambio está fusionado en `main` con los checks en verde.
2. Se crea la GitHub Release sobre `main` con el tag `vX.Y.Z` (en Releases → Draft a new release, o `gh release create v0.0.5 --target main`) y las notas de esa sección del CHANGELOG.
3. Al publicarla, `publish.yml` construye el paquete una sola vez, lo revisa con `twine check --strict` y comprueba que el tag sea la versión construida (setuptools-scm la saca del tag): si no coinciden, se detiene sin subir nada.
4. El job `publish` espera la aprobación del autor en el entorno `pypi` de GitHub (Settings → Environments), y entonces sube a PyPI con las atestaciones del build.

PyPI no permite reemplazar ni borrar una versión ya publicada: si sale mal, se publica la siguiente (`0.0.6`) y, si hace falta, se marca la mala como *yanked* en PyPI.

Configuración, una vez por proyecto: en pypi.org, el proyecto `scavengr` tiene registrado el Trusted Publisher con el propietario `JasRockr`, el repositorio `Scavengr`, el workflow `publish.yml` y el entorno `pypi`; en GitHub, el entorno `pypi` exige la aprobación del autor.

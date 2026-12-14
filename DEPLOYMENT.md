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
- **La consola del navegador muestra un 404 de `api.github.com/.../releases/latest`.** El encabezado del tema busca la última GitHub Release para mostrar la versión, y el repositorio aún no tiene ninguna. Desaparece con la primera Release.
- **Los diagramas Mermaid se cargan desde unpkg.** En una red lenta tardan unos segundos en dibujarse.

## Si algo falla

- **El job `docs` falla en un PR:** corre `mkdocs build --strict` en local. El mensaje dice el archivo y la línea.
- **El despliegue falla con un error de permisos o de entorno:** revisa que Settings → Pages tenga Source en GitHub Actions y que el entorno `github-pages` permita desplegar desde `main`.
- **El dominio deja de responder:** revisa el CNAME en Cloudflare y el estado del dominio en Settings → Pages. Si el certificado venció, quita y vuelve a guardar el dominio.

## Releases

La publicación en PyPI es manual, con `scripts/publish.ps1`. El proceso, los requisitos y la recuperación de errores están en [`scripts/README.md`](scripts/README.md). Las reglas de `main` que el script encuentra están en [`.github/BRANCH_PROTECTION_GUIDE.md`](.github/BRANCH_PROTECTION_GUIDE.md).

# Protección de `main`

`main` está protegida con el ruleset **`deploy-main`** (Settings → Rules → Rulesets). Estas son sus reglas:

| Regla | Efecto |
| --- | --- |
| Restrict deletions | No se puede borrar `main` |
| Block force pushes | No se puede reescribir su historial |
| Require status checks to pass | Para actualizar `main` tienen que pasar `test`, `lint`, `security` y `docs`, sobre una rama al día con `main` |

El ruleset no exige PR ni aprobaciones, pero un push directo también tiene que pasar los cuatro checks. El rol de administrador del repositorio está en la lista de bypass.

## Los checks

`lint`, `security` y `test` salen de `.github/workflows/ci.yml`; `docs`, de `.github/workflows/docs.yml`. Los dos workflows corren en cada PR, en cada push a `main` y a mano (`workflow_dispatch`):

| Check | Qué revisa |
| --- | --- |
| `lint` | `ruff check` (errores reales y orden de los imports) y `ruff format --check` sobre `scavengr`, `tests` y `scripts`. El informe de estilo y mypy se muestra, pero no bloquea |
| `security` | `bandit -r scavengr -ll` y `pip-audit` sobre las dependencias instaladas |
| `test` | Pasa solo si pasaron todas las combinaciones de `unit` (Python 3.11–3.14 en Ubuntu y 3.14 en Windows y macOS), de `lab` (Python 3.11 y 3.14 contra el laboratorio de `tests/lab`) y de `installer` (instalar y desinstalar con `install/` en Linux, macOS y Windows, con pipx y con uv) |
| `docs` | `mkdocs build --strict`: la documentación se arma sin avisos (enlaces rotos, docstrings que no coinciden con la firma) |

Si se agrega, quita o renombra un job de `ci.yml` o de `docs.yml`, hay que revisar que estos nombres sigan coincidiendo con los del ruleset; si no, ningún PR se podrá fusionar.

## Consultar el ruleset

```bash
gh api repos/JasRockr/Scavengr/rulesets
gh api repos/JasRockr/Scavengr/rulesets/<id>
```

## Publicar en PyPI

Lo publica `.github/workflows/publish.yml` al publicar una GitHub Release, con Trusted Publishing y la aprobación del autor en el entorno `pypi`. Nada se publica desde un equipo ni con push directo a `main`: el commit de la versión llega a `main` por PR, con los cuatro checks. El procedimiento está en [DEPLOYMENT.md](../DEPLOYMENT.md#releases).

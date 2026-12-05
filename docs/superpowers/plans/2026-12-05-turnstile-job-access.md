# Turnstile por job y rate limit completo — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que ningún `GET` de job, texto o descarga responda sin prueba de una verificación Turnstile, y que `/api/*` tenga rate limit en el edge, incluso si se accede directo a CloudFront con el secreto de origen.

**Architecture:** Turnstile se sigue validando en los dos `POST` de creación. Al verificarlo, la API emite un token HMAC firmado, ligado al `job_id` y a su expiración. Todos los `GET` de job/texto/descarga exigen `X-Imgopt-Job-Token`; el frontend lo guarda junto al job en `sessionStorage`. Cada job tiene además un tope de lecturas por hora en la aplicación. El rate limit de creación se mueve antes de Turnstile y la regla de Cloudflare pasa de `/api/v1/uploads` a todo `/api/*`.

**Tech Stack:** FastAPI, Pydantic, `hmac`/`hashlib` (stdlib), React/Astro, Terraform (Cloudflare provider), pytest, Vitest, Playwright.

**Spec:** hallazgos verificados de la auditoría del 2026-12-05 (sección «Problema» de este documento).

## Global Constraints

- No añadir dependencias: el token usa `hmac`, `hashlib`, `base64` y `secrets.compare_digest` de la stdlib.
- El token expira junto con el job (`expires_at`), no antes: el polling y la reanudación deben seguir funcionando.
- No hay cuentas ni cookies de sesión. El token es la única credencial de lectura.
- Un token del job A no puede leer el job B.
- No imprimir secretos en logs, tests ni salidas de comandos.
- Mantener el formato problem+json y los códigos existentes; el nuevo código es `job_token_invalid` con HTTP 403.
- Cloudflare Free solo admite una regla de rate limit, periodo de 10 s y expresiones por path. La regla debe cubrir `/api/*`.
- El tope de lecturas por job debe permitir el polling normal (una pestaña cada 2 s durante 15 min ≈ 450 lecturas) y cortar el abuso automatizado con un solo token.
- El perfil local no debe requerir AWS, Cloudflare ni Turnstile reales.

## Problema y decisión

La auditoría verificó en vivo:

- `CF-Turnstile-Response` solo se valida en `POST /api/v1/uploads` y `POST /api/v1/ocr/uploads`.
- `GET /api/v1/jobs/{id}`, `/download`, `GET /api/v1/ocr/jobs/{id}`, `/text` y `/download` devuelven `200` sin Turnstile.
- Con el secreto de origen, CloudFront directo devuelve `200` en esas mismas lecturas.
- El rate limit de Cloudflare solo cubre `/api/v1/uploads`; las lecturas y OCR no tienen límite de edge.

**Por qué no se envía `CF-Turnstile-Response` en cada GET:** Cloudflare documenta que cada token dura 300 s y es de un solo uso. El job vive 24 h y el frontend hace polling cada 2 s; pedir un token nuevo por lectura rompería el polling y multiplicaría los desafíos. El token HMAC es la prueba equivalente: se emite una sola vez, tras la verificación Turnstile, y se exige en cada lectura.

**Excepción explícita:** `GET /api/v1/config`, `GET /api/v1/ocr/config` y `GET /api/v1/healthz` siguen públicos porque no contienen datos de usuario y el frontend los necesita antes de renderizar el widget. No se cambian.

## Review Focus

- Token de un job usado contra otro job → 403, nunca 200.
- Token expirado o firmado con otra clave → 403.
- UUID válido sin token → 403; UUID inválido → 410; UUID válido con token válido pero job inexistente → 410.
- `sessionStorage` bloqueado o valor legado (solo el ID, sin token) → se limpia y se muestra «expirado», sin excepción no capturada.
- Rate limit antes de Turnstile: los intentos con token inválido consumen cuota y el intento N+1 devuelve 429.
- Tope de lecturas por job: el polling normal pasa; el job que excede su cuota por hora recibe 429 aunque el token sea válido.
- Polling con el rate limit de edge: una pestaña a 0,5 req/s debe pasar; la ráfaga de un bot debe recibir 429.

---

### Task 1: Codec HMAC del token de job

**Files:**
- Create: `apps/api/src/imgopt/domain/job_token.py`
- Modify: `apps/api/src/imgopt/domain/errors.py`
- Test: `apps/api/tests/domain/test_job_token.py`

**Interfaces:**
- Consumes: `JobId` de `imgopt.domain.values`.
- Produces:
  - `JobTokenCodec(secret: bytes)`
  - `JobTokenCodec.issue(*, job_id: JobId, expires_at: datetime) -> str`
  - `JobTokenCodec.verify(*, token: str, job_id: JobId, now: datetime) -> None`
  - `InvalidJobToken` (`code="job_token_invalid"`, `status=403`)

- [ ] **Step 1: Escribir los tests que fallan**

```python
import pytest
from datetime import timedelta

from imgopt.domain.errors import InvalidJobToken
from imgopt.domain.job_token import JobTokenCodec
from imgopt.domain.values import JobId
from tests.helpers import FIXED_NOW

pytestmark = pytest.mark.unit


def _codec() -> JobTokenCodec:
    return JobTokenCodec(secret=b"unit-test-secret-not-for-production")


def test_round_trip_accepts_its_own_token() -> None:
    codec = _codec()
    job_id = JobId.new()
    token = codec.issue(job_id=job_id, expires_at=FIXED_NOW + timedelta(hours=1))
    codec.verify(token=token, job_id=job_id, now=FIXED_NOW)


def test_rejects_token_for_another_job() -> None:
    codec = _codec()
    token = codec.issue(job_id=JobId.new(), expires_at=FIXED_NOW + timedelta(hours=1))
    with pytest.raises(InvalidJobToken):
        codec.verify(token=token, job_id=JobId.new(), now=FIXED_NOW)


def test_rejects_expired_token() -> None:
    codec = _codec()
    job_id = JobId.new()
    token = codec.issue(job_id=job_id, expires_at=FIXED_NOW)
    with pytest.raises(InvalidJobToken):
        codec.verify(token=token, job_id=job_id, now=FIXED_NOW)


def test_rejects_tampered_token() -> None:
    codec = _codec()
    job_id = JobId.new()
    token = codec.issue(job_id=job_id, expires_at=FIXED_NOW + timedelta(hours=1))
    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    with pytest.raises(InvalidJobToken):
        codec.verify(token=tampered, job_id=job_id, now=FIXED_NOW)


@pytest.mark.parametrize("token", ["", "v1", "v1.nope", "v1.a.b.c.d"])
def test_rejects_malformed_token(token: str) -> None:
    with pytest.raises(InvalidJobToken):
        _codec().verify(token=token, job_id=JobId.new(), now=FIXED_NOW)
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `cd apps/api; uv run pytest tests/domain/test_job_token.py -v`
Expected: FAIL con `ModuleNotFoundError: imgopt.domain.job_token`.

- [ ] **Step 3: Implementar**

Formato del token: `v1.<job_id>.<exp_epoch>.<mac>`, donde `mac = base64url(hmac_sha256(secret, "v1.<job_id>.<exp_epoch>"))` sin padding. `verify` exige cuatro partes, versión `v1`, `job_id` igual al solicitado, `exp_epoch > int(now.timestamp())` y comparación con `secrets.compare_digest`.

En `errors.py`:

```python
class InvalidJobToken(DomainError):
    code = "job_token_invalid"
    status = 403
    title = "Job access denied"
```

Cualquier token ausente, malformado, caducado o de otro job lanza `InvalidJobToken("A valid job token is required.")`; no distinguir el motivo en el mensaje.

- [ ] **Step 4: Ejecutar y verificar que pasa**

Run: `cd apps/api; uv run pytest tests/domain/test_job_token.py -v`
Expected: 8 passed.

- [ ] **Step 5: Commit**

```powershell
git add apps/api/src/imgopt/domain/job_token.py apps/api/src/imgopt/domain/errors.py apps/api/tests/domain/test_job_token.py
git commit -m "feat(api): add job-scoped HMAC access tokens"
```

---

### Task 2: Composición, configuración y secreto en SSM

**Files:**
- Modify: `apps/api/src/imgopt/config.py`
- Modify: `apps/api/src/imgopt/bootstrap.py`
- Modify: `infra/modules/api/main.tf`
- Test: `apps/api/tests/adapters/test_bootstrap.py`

**Interfaces:**
- Consumes: `JobTokenCodec` de Task 1.
- Produces: `Container.job_tokens: JobTokenCodec`; `Settings.job_token_secret_param: str | None`; SSM `/<project>/<env>/job-token/secret`; env `IMGOPT_JOB_TOKEN_SECRET_PARAM`.

- [ ] **Step 1: Escribir el test que falla**

Añadir a `test_bootstrap.py`:

```python
def test_local_container_issues_and_verifies_job_tokens(tmp_path) -> None:
    from datetime import timedelta
    from imgopt.domain.values import JobId

    settings = Settings(
        _env_file=None,
        app_profile="local",
        local_storage_dir=tmp_path / "storage",
    )
    container = build_container(settings)
    job_id = JobId.new()
    token = container.job_tokens.issue(
        job_id=job_id,
        expires_at=container.clock.now() + timedelta(minutes=5),
    )
    container.job_tokens.verify(token=token, job_id=job_id, now=container.clock.now())
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `cd apps/api; uv run pytest tests/adapters/test_bootstrap.py::test_local_container_issues_and_verifies_job_tokens -v`
Expected: FAIL con `AttributeError: 'Container' object has no attribute 'job_tokens'`.

- [ ] **Step 3: Implementar**

- `Settings`: `job_token_secret_param: str | None = None`.
- `bootstrap.py`:
  - `from secrets import token_bytes`.
  - Clave local y de `aws` con `aws_endpoint_url`: `token_bytes(32)`.
  - En `aws` sin endpoint: exigir `job_token_secret_param` y leerla con `SsmParameterStore.get`; si está vacía, `ValueError("The job token secret parameter must not be empty.")`.
  - `job_tokens = JobTokenCodec(secret=key)` una sola vez, después de las ramas local/aws.
  - Añadir `job_tokens` al dataclass `Container` y al constructor.
- `infra/modules/api/main.tf`:
  - `random_password.job_token` de 64 caracteres alfanuméricos.
  - `aws_ssm_parameter.job_token_secret` tipo `SecureString`, nombre `/${var.project_name}/${var.environment}/job-token/secret`.
  - En `aws_lambda_function.api.environment.variables`: `IMGOPT_JOB_TOKEN_SECRET_PARAM = aws_ssm_parameter.job_token_secret.name`.
- No cambiar la política IAM: ya permite `ssm:GetParameter` en `/${project_name}/${environment}/*`.

- [ ] **Step 4: Ejecutar y verificar**

Run: `cd apps/api; uv run pytest tests/adapters/test_bootstrap.py -v`
Expected: todos pasan.

Run: `cd infra/modules/api; terraform fmt -check`
Run: `cd infra/envs/dev; terraform validate`
Expected: `Success! The configuration is valid.`

- [ ] **Step 5: Commit**

```powershell
git add apps/api/src/imgopt/config.py apps/api/src/imgopt/bootstrap.py apps/api/tests/adapters/test_bootstrap.py infra/modules/api/main.tf
git commit -m "feat(api): load the job token secret from SSM"
```

---

### Task 3: Contrato HTTP — emitir en POST y exigir en lecturas

**Files:**
- Modify: `apps/api/src/imgopt/adapters/inbound/http/schemas.py`
- Modify: `apps/api/src/imgopt/adapters/inbound/http/mapper.py`
- Modify: `apps/api/src/imgopt/adapters/inbound/http/router.py`
- Modify: `apps/api/src/imgopt/adapters/inbound/http/app.py`
- Modify: `apps/api/tests/adapters/test_http.py`
- Modify: `apps/api/tests/adapters/test_ocr_http.py`
- Modify: `apps/api/tests/contract/test_contracts.py`
- Create: `apps/api/tests/adapters/test_job_access.py`
- Regenerate: `packages/contracts/openapi.json`, `apps/web/src/lib/api-types.ts`

**Interfaces:**
- Consumes: `container.job_tokens` de Task 2.
- Produces: `accessToken: string` en `CreateUploadResponse` y `OcrCreateUploadResponse`; header `X-Imgopt-Job-Token` obligatorio en los cinco `GET` de job/texto/descarga; 403 problem+json `job_token_invalid`.

- [ ] **Step 1: Escribir el test de acceso que falla**

`apps/api/tests/adapters/test_job_access.py`:

```python
import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.component

UPLOAD = {
    "filename": "foto.jpg",
    "contentType": "image/jpeg",
    "bytes": 1024,
    "tool": "optimize",
}
OCR_UPLOAD = {"filename": "escaneo.pdf", "contentType": "application/pdf", "bytes": 1024}


def _create(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/uploads",
        json=UPLOAD,
        headers={"CF-Turnstile-Response": "test-token", "x-amz-content-sha256": "a" * 64},
    )
    assert response.status_code == 201
    return response.json()


def test_create_response_carries_a_job_token(client: TestClient) -> None:
    created = _create(client)
    assert created["accessToken"]
    assert created["accessToken"] != created["jobId"]


def test_read_without_token_is_forbidden(client: TestClient) -> None:
    job_id = _create(client)["jobId"]
    response = client.get(f"/api/v1/jobs/{job_id}")
    assert response.status_code == 403
    assert response.json()["code"] == "job_token_invalid"


def test_read_with_token_succeeds(client: TestClient) -> None:
    created = _create(client)
    response = client.get(
        f"/api/v1/jobs/{created['jobId']}",
        headers={"X-Imgopt-Job-Token": created["accessToken"]},
    )
    assert response.status_code == 200


def test_token_cannot_read_another_job(client: TestClient) -> None:
    first, second = _create(client), _create(client)
    response = client.get(
        f"/api/v1/jobs/{first['jobId']}",
        headers={"X-Imgopt-Job-Token": second["accessToken"]},
    )
    assert response.status_code == 403


def test_expired_token_is_forbidden(client: TestClient) -> None:
    from datetime import timedelta
    from imgopt.domain.values import JobId

    created = _create(client)
    container = client.app.state.container
    token = container.job_tokens.issue(
        job_id=JobId.parse(created["jobId"]),
        expires_at=container.clock.now() - timedelta(seconds=1),
    )
    response = client.get(
        f"/api/v1/jobs/{created['jobId']}",
        headers={"X-Imgopt-Job-Token": token},
    )
    assert response.status_code == 403


def test_ocr_text_and_download_require_the_token(client: TestClient) -> None:
    response = client.post(
        "/api/v1/ocr/uploads",
        json=OCR_UPLOAD,
        headers={"CF-Turnstile-Response": "test-token", "x-amz-content-sha256": "a" * 64},
    )
    created = response.json()
    for path in (
        f"/api/v1/ocr/jobs/{created['jobId']}",
        f"/api/v1/ocr/jobs/{created['jobId']}/text",
        f"/api/v1/ocr/jobs/{created['jobId']}/download/markdown",
    ):
        assert client.get(path).status_code == 403
        assert (
            client.get(path, headers={"X-Imgopt-Job-Token": created["accessToken"]}).status_code
            != 403
        )
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `cd apps/api; uv run pytest tests/adapters/test_job_access.py -v`
Expected: FAIL porque `accessToken` no existe y los GET devuelven 200/409 sin token.

- [ ] **Step 3: Implementar el contrato**

- `schemas.py`: `access_token: str` en las dos respuestas de creación.
- `mapper.py`: `to_create_upload_response(result, *, access_token: str)` y `to_create_ocr_upload_response(result, *, access_token: str)`.
- `router.py`:
  - `JobAccess = Annotated[None, Depends(job_access)]`.
  - `job_access(job_id, container, job_token: Header(alias="X-Imgopt-Job-Token") = None)` llama a `container.job_tokens.verify(token=job_token or "", job_id=JobId.parse(job_id), now=container.clock.now())`.
  - Añadir `_: JobAccess` a `get_job`, `request_download`, `get_ocr_job`, `request_ocr_download` y `get_ocr_text`.
  - Añadir `403: _PROBLEM` a las `responses` de esos cinco endpoints.
  - En los dos POST, emitir el token con `container.job_tokens.issue(job_id=result.job.id, expires_at=result.job.expires_at)` y pasarlo al mapper.
  - No tocar `get_ocr_text`/handlers de aplicación: la comprobación es de transporte, como `OriginAuthMiddleware`.
- `app.py`: añadir `"X-Imgopt-Job-Token"` a `allow_headers` del CORS local.

- [ ] **Step 4: Actualizar los tests existentes y el contrato**

- En `test_http.py` y `test_ocr_http.py`, todo `client.get` contra `/api/v1/(ocr/)jobs/...` debe enviar el header. Usar el `accessToken` devuelto por la creación; para jobs fabricados con `succeeded_job`/`succeeded_ocr_job`, emitirlo con `client.app.state.container.job_tokens.issue(...)`.
- `test_unknown_or_malformed_job_returns_410`: mantener `410` para `not-a-uuid`; el UUID válido sin token ahora es `403`; con token válido para ese UUID, `410`.
- `test_contracts.py`:
  - Cambiar la aserción de `"403" not in ...` por `"403" in ...`.
  - Añadir que `X-Imgopt-Job-Token` aparece en los parámetros de `GET /api/v1/jobs/{job_id}`.
- Regenerar contrato y tipos:

```powershell
cd apps/api
uv run python scripts/export_openapi.py
cd ../..
pnpm --filter @imgopt/web types:api
```

- [ ] **Step 5: Ejecutar y verificar**

Run: `cd apps/api; uv run pytest -m "unit or component or contract" -v`
Expected: todos pasan, incluido `test_openapi_is_committed_and_current`.

Run: `git diff --exit-code packages/contracts/openapi.json apps/web/src/lib/api-types.ts`
Expected: sin salida (los artefactos regenerados quedaron en el commit).

- [ ] **Step 6: Commit**

```powershell
git add apps/api/src/imgopt/adapters/inbound/http apps/api/tests packages/contracts/openapi.json apps/web/src/lib/api-types.ts
git commit -m "feat(api): require a job token for every job read"
```

---

### Task 4: Frontend — guardar y enviar el token

**Files:**
- Create: `apps/web/src/lib/job-session.ts`
- Create: `apps/web/tests/job-session.test.ts`
- Modify: `apps/web/src/lib/poll.ts`
- Modify: `apps/web/src/components/OcrApp.tsx`
- Modify: `apps/web/src/components/OptimizerApp.tsx`

**Interfaces:**
- Consumes: `accessToken` de Task 3.
- Produces:
  - `JobSession = { jobId: string; accessToken: string }`
  - `parseJobSession(raw: string | null): JobSession | null`
  - `readJobSession(key: string): JobSession | null`
  - `storeJobSession(key: string, session: JobSession): void`
  - `clearJobSession(key: string): void`
  - `pollJob(session: JobSession, onUpdate, signal)` en `lib/poll.ts`

- [ ] **Step 1: Escribir el test que falla**

`apps/web/tests/job-session.test.ts`:

```ts
import { describe, expect, it } from "vitest";
import { parseJobSession } from "../src/lib/job-session";

describe("parseJobSession", () => {
  it("parses a stored session", () => {
    expect(parseJobSession('{"jobId":"j","accessToken":"t"}')).toEqual({
      jobId: "j",
      accessToken: "t",
    });
  });

  it("rejects the legacy plain job id", () => {
    expect(parseJobSession("41fe6c0b-5097-402b-b4fe-4ecbfcc12ef1")).toBeNull();
  });

  it("rejects an incomplete or malformed value", () => {
    expect(parseJobSession('{"jobId":"j"}')).toBeNull();
    expect(parseJobSession("{")).toBeNull();
    expect(parseJobSession("")).toBeNull();
  });
});
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `pnpm --filter @imgopt/web test -- job-session`
Expected: FAIL porque el módulo no existe.

- [ ] **Step 3: Implementar**

- `job-session.ts`: JSON en `sessionStorage`; `parseJobSession` valida strings no vacíos; las funciones de storage capturan excepciones (modo privado) y devuelven `null`/no-op.
- `poll.ts`: recibir `JobSession`, enviar `"X-Imgopt-Job-Token": session.accessToken` y usar `session.jobId`.
- `OcrApp.tsx`:
  - Sustituir las funciones `readJobId`/`storeJobId`/`clearJobId` por el helper con `JOB_KEY = "imgopt.ocr.jobId"`.
  - En `handleSubmit`, `storeJobSession(JOB_KEY, { jobId: data.jobId, accessToken: data.accessToken })` y pasar la sesión a `pollJob`.
  - En el efecto de reanudación, `readJobSession`; si es `null`, limpiar y no hacer polling.
  - `loadText` y `download` reciben/envían el header.
- `OptimizerApp.tsx`:
  - Mismo helper con `JOB_KEY = "imgopt.jobId"`.
  - Guardar la sesión al recibir el ticket y en un `useRef` para `handleDownload`.
  - `startPolling(session)` y `pollJob(session, ...)`.
  - `clearJobSession` en reset y en `job_gone`.

- [ ] **Step 4: Ejecutar y verificar**

Run: `pnpm --filter @imgopt/web test`
Expected: todos pasan.

Run: `pnpm --filter @imgopt/web check`
Expected: sin errores de tipos.

- [ ] **Step 5: Commit**

```powershell
git add apps/web/src/lib/job-session.ts apps/web/src/lib/poll.ts apps/web/src/components/OcrApp.tsx apps/web/src/components/OptimizerApp.tsx apps/web/tests/job-session.test.ts
git commit -m "feat(web): send the job token on every job read"
```

---

### Task 5: E2E — el flujo directo a la API también usa el token

**Files:**
- Modify: `tests/e2e/specs/signed-url.spec.ts`

**Interfaces:**
- Consumes: `accessToken` de `POST /api/v1/uploads`.

- [ ] **Step 1: Actualizar el spec**

Añadir `accessToken: string` a `UploadTicket` y enviar `{ "X-Imgopt-Job-Token": ticket.accessToken }` en el `request.get` del polling y en el de `download/optimized`. Los specs de UI (`upload.spec.ts`, `ocr.spec.ts`) no cambian: el componente ya envía el header.

- [ ] **Step 2: Ejecutar el E2E local**

Run: `pnpm test:e2e -- signed-url`
Expected: el ticket se crea, el polling llega a `succeeded`, la descarga firmada devuelve `200` y la firma manipulada devuelve `403`.

Si el stack local no está levantado, dejar constancia de `IMPLEMENTED — NOT FULLY VERIFIED` y no afirmar que pasó.

- [ ] **Step 3: Commit**

```powershell
git add tests/e2e/specs/signed-url.spec.ts
git commit -m "test(e2e): authenticate direct API reads with the job token"
```

---

### Task 6: Rate limit de aplicación antes de Turnstile

**Files:**
- Modify: `apps/api/src/imgopt/application/create_upload/handler.py`
- Modify: `apps/api/src/imgopt/application/create_ocr_upload/handler.py`
- Modify: `apps/api/tests/adapters/test_http.py`
- Modify: `apps/api/tests/adapters/test_ocr_http.py`

**Interfaces:**
- Consumes: `RateLimiter.hit` existente.
- Produces: los intentos con captcha inválido consumen la cuota; el intento que excede devuelve 429 antes de llamar a Siteverify.

- [ ] **Step 1: Escribir los tests que fallan**

En `test_http.py`:

```python
def test_failed_captcha_attempts_count_against_the_rate_limit(settings: Settings) -> None:
    limited = settings.model_copy(update={"rate_limit_per_hour": 2})
    with TestClient(create_app(limited)) as client:
        statuses = [
            client.post("/api/v1/uploads", json=_payload()).status_code
            for _ in range(3)
        ]
    assert statuses == [400, 400, 429]
```

En `test_ocr_http.py`, el equivalente con `/api/v1/ocr/uploads` y `headers={"x-amz-content-sha256": "a" * 64}` sin `CF-Turnstile-Response`.

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `cd apps/api; uv run pytest tests/adapters/test_http.py::test_failed_captcha_attempts_count_against_the_rate_limit tests/adapters/test_ocr_http.py::test_failed_ocr_captcha_attempts_count_against_the_rate_limit -v`
Expected: FAIL con `[400, 400, 400]` (Turnstile corre antes que el contador).

- [ ] **Step 3: Implementar**

En ambos handlers, mover el bloque `rate_limiter.hit(...)` antes de `captcha.verify(...)`. Mantener el orden: validación de payload → rate limit → Turnstile. Actualizar el docstring de la clase a «checks the rate limit, then Turnstile».

- [ ] **Step 4: Ejecutar y verificar**

Run: `cd apps/api; uv run pytest -m component -v`
Expected: todos pasan.

- [ ] **Step 5: Commit**

```powershell
git add apps/api/src/imgopt/application/create_upload/handler.py apps/api/src/imgopt/application/create_ocr_upload/handler.py apps/api/tests/adapters/test_http.py apps/api/tests/adapters/test_ocr_http.py
git commit -m "fix(api): count captcha failures against the rate limit"
```

---

### Task 7: Rate limit de Cloudflare para todo `/api/*`

**Files:**
- Modify: `infra/modules/dns/main.tf`
- Modify: `infra/modules/dns/variables.tf`
- Modify: `infra/envs/dev/variables.tf`
- Modify: `infra/envs/prod/variables.tf`

**Interfaces:**
- Consumes: regla `cloudflare_ruleset.upload_rate_limit` existente.
- Produces: expresión `starts_with(http.request.uri.path, "/api/")`; umbral por defecto `30` por `10 s`, mitigación `10 s`.

- [ ] **Step 1: Cambiar la regla**

- `expression = "(http.request.uri.path eq \"/api/v1/uploads\" or http.request.uri.path eq \"/api/v1/ocr/uploads\")"` → `expression = "starts_with(http.request.uri.path, \"/api/\")"`.
- `description` → `"/api/* per IP"`; nombre del ruleset → `"... api rate limit"` (mantener la dirección del recurso para no recrearlo).
- Actualizar el comentario: la regla cubre polling y OCR; el límite fino de creación vive en la aplicación.
- `rate_limit_requests` por defecto `30` en `modules/dns/variables.tf`, `envs/dev/variables.tf` y `envs/prod/variables.tf`.

30/10 s = 3 req/s por IP: deja pasar una pestaña que hace polling cada 2 s y una segunda pestaña, y corta una ráfaga automatizada. La regla es una sola porque Free solo permite una y solo puede expresarse por path.

- [ ] **Step 2: Verificar el plan**

```powershell
cd infra/envs/dev
terraform fmt -check -recursive ../../modules/dns
terraform validate
terraform plan -target=module.dns.cloudflare_ruleset.upload_rate_limit -no-color
```

Expected: `Success! The configuration is valid.` y un único cambio de `expression`/`ratelimit.requests_per_period`. No aplicar en este task: el apply es una decisión de despliegue.

- [ ] **Step 3: Commit**

```powershell
git add infra/modules/dns/main.tf infra/modules/dns/variables.tf infra/envs/dev/variables.tf infra/envs/prod/variables.tf
git commit -m "fix(edge): rate limit every API path"
```

---

### Task 8: Tope de lecturas por job en la aplicación

**Files:**
- Modify: `apps/api/src/imgopt/config.py`
- Modify: `apps/api/src/imgopt/bootstrap.py`
- Modify: `apps/api/src/imgopt/adapters/inbound/http/router.py`
- Modify: `apps/api/tests/adapters/test_job_access.py`

**Interfaces:**
- Consumes: `RateLimiter.hit` y `RateLimited`.
- Produces: `Container.rate_limiter`; `Settings.read_rate_limit_per_hour` (1200); 429 problem+json desde `job_access` cuando el job excede su cuota.

- [ ] **Step 1: Escribir el test que falla**

Añadir a `test_job_access.py` (con `from imgopt.adapters.inbound.http.app import create_app` y `from imgopt.config import Settings`):

```python
def test_reads_are_limited_per_job(settings: Settings) -> None:
    limited = settings.model_copy(update={"read_rate_limit_per_hour": 0})
    with TestClient(create_app(limited)) as client:
        created = _create(client)
        response = client.get(
            f"/api/v1/jobs/{created['jobId']}",
            headers={"X-Imgopt-Job-Token": created["accessToken"]},
        )
    assert response.status_code == 429
    assert response.json()["code"] == "rate_limited"
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `cd apps/api; uv run pytest tests/adapters/test_job_access.py::test_reads_are_limited_per_job -v`
Expected: FAIL con 200 (no hay tope de lecturas).

- [ ] **Step 3: Implementar**

- `Settings`: `read_rate_limit_per_hour: int = 1200`.
- `bootstrap.py`: añadir `rate_limiter` al dataclass `Container` y al constructor (ya existe la variable en ambas ramas).
- `router.py`: en `job_access`, después de `verify`, llamar a `container.rate_limiter.hit(subject=f"read:{job_id}", limit=container.settings.read_rate_limit_per_hour, window_seconds=3600)`; si `not decision.allowed`, lanzar `RateLimited("Read limit reached. Try again later.", retry_after=decision.retry_after)`.
- El subject es el `job_id`, no la IP: un atacante con el secreto de origen puede falsificar `CF-Connecting-IP`, pero no puede fabricar un token válido para otro job.

El tope es 1200/h: deja margen para 450 polls de 15 min y dos pestañas, y limita el coste de un token filtrado. Añade una escritura en DynamoDB por lectura; es el precio de cubrir el bypass de CloudFront.

- [ ] **Step 4: Ejecutar y verificar**

Run: `cd apps/api; uv run pytest -m component -v`
Expected: todos pasan, incluido el 429 por job.

- [ ] **Step 5: Commit**

```powershell
git add apps/api/src/imgopt/config.py apps/api/src/imgopt/bootstrap.py apps/api/src/imgopt/adapters/inbound/http/router.py apps/api/tests/adapters/test_job_access.py
git commit -m "feat(api): cap job reads per hour"
```

---

### Task 9: Verificación en vivo post-deploy

**Files:** ninguno.

- [ ] **Step 1: Comprobar el contrato público**

```powershell
# Sin Turnstile: 400 captcha_failed
curl.exe -sS -o NUL -w "%{http_code}" -X POST https://imgopt-dev.edwinpacheco.me/api/v1/ocr/uploads -H "content-type: application/json" --data "{\"filename\":\"x.pdf\",\"contentType\":\"application/pdf\",\"bytes\":100}"

# Sin token de job: 403 job_token_invalid
curl.exe -sS -o NUL -w "%{http_code}" https://imgopt-dev.edwinpacheco.me/api/v1/ocr/jobs/00000000-0000-4000-8000-000000000000
```

Expected: `400` y `403`.

- [ ] **Step 2: Comprobar el bypass a CloudFront**

Con el secreto de origen en una variable (sin imprimirlo), pedir el mismo job a `https://d2cdaudhdipyh.cloudfront.net`. Expected: `403` sin token de job, `200` con un token válido emitido por un job propio.

- [ ] **Step 3: Comprobar el rate limit de edge**

Desde una sesión limpia, 31 `GET` seguidos a `/api/v1/healthz` (sin token, no tocan datos). Expected: los primeros 30 pasan y el 31 devuelve `429` con `Retry-After: 10`. No ejecutar ráfagas mayores.

- [ ] **Step 4: Comprobar el flujo de UI**

En `/es/ocr` y `/es/optimize/`: crear un job, ver el polling, recargar la pestaña (debe reanudar con el token de `sessionStorage`) y descargar. Expected: sin errores de red y descarga correcta.

---

## Criterios de aceptación

- `POST /api/v1/uploads` y `/ocr/uploads` siguen devolviendo `400 captcha_failed` sin Turnstile válido.
- Toda lectura de job/texto/descarga devuelve `403 job_token_invalid` sin `X-Imgopt-Job-Token`, incluso con el secreto de origen y por CloudFront directo.
- Un token de otro job devuelve `403`; un token caducado devuelve `403`.
- El polling de una pestaña funciona con el rate limit de edge y el tope por job.
- Los intentos con captcha inválido consumen la cuota y el exceso devuelve `429`.
- Un job que supera `read_rate_limit_per_hour` devuelve `429` aunque su token sea válido.
- `GET /config`, `/ocr/config` y `/healthz` siguen públicos.
- `pytest -m "unit or component or contract"`, `pnpm --filter @imgopt/web test`, `pnpm check` y el E2E de `signed-url` pasan.

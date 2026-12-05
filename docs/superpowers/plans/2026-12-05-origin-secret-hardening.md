# Rotación del secreto de origen y hardening operativo — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sacar de circulación el secreto de origen expuesto en la auditoría, dejar de publicar valores de Terraform en logs/SUMMARY y documentar qué riesgos residuales se aceptan y cuándo revisarlos.

**Architecture:** Solo infraestructura y operación; no cambia código de aplicación. La rotación reemplaza el `random_password`, actualiza SSM, la regla de Cloudflare y la CloudFront Function, y fuerza un cold start de la API. El workflow de plan deja de imprimir el diff y solo publica direcciones y acciones de los recursos.

**Tech Stack:** Terraform 1.17, AWS CLI, Cloudflare provider, GitHub Actions.

**Spec:** hallazgos verificados de la auditoría del 2026-12-05 (secciones «Bypass» y «Terraform state/plan role»).

## Global Constraints

- No imprimir el secreto en la terminal, en logs de CI ni en el SUMMARY del workflow.
- No aplicar cambios en producción sin aprobación explícita; este plan se ejecuta primero en `dev`.
- La rotación provoca una ventana breve de `403` mientras CloudFront propaga la nueva Function; es esperada y se verifica al final.
- No se toca el secreto de Turnstile ni la clave privada de CloudFront en este plan.
- El state de Terraform sigue siendo la fuente de verdad; no editarlo a mano.

## Review Focus

- Un `GET /api/v1/healthz` por CloudFront directo con el secreto viejo debe devolver `403` después de la rotación.
- La misma petición con el secreto nuevo debe devolver `200`.
- El sitio público por Cloudflare debe seguir funcionando después de la ventana de propagación.
- El workflow de plan no debe volcar valores de recursos en el log ni en el SUMMARY.
- El README debe permitir repetir la rotación sin consultar la conversación de la auditoría.

---

### Task 1: Rotar el secreto de origen

**Files:**
- Modify: `infra/README.md` (añadir el comando exacto de cold start y la verificación)

**Interfaces:**
- Consumes: `module.dns.random_password.origin_secret` y el procedimiento existente de `infra/README.md`.
- Produces: secreto nuevo en SSM, regla de Cloudflare y CloudFront Function; instancias de API con el valor nuevo.

- [ ] **Step 1: Confirmar que no hay un apply pendiente que mezcle cambios**

```powershell
cd infra/envs/dev
terraform plan -input=false -out=tfplan > plan.log 2>&1
if ($LASTEXITCODE -ne 0) { Get-Content plan.log -Tail 80; throw "plan failed" }
terraform show -json tfplan |
  ConvertFrom-Json |
  Select-Object -ExpandProperty resource_changes |
  Select-Object address, @{n = "actions"; e = { $_.change.actions -join "/" } }
```

Expected: solo los cambios que ya se conocen. Este comando imprime direcciones y acciones, nunca valores. Si aparece algo inesperado, detenerse y revisarlo antes de rotar.

- [ ] **Step 2: Rotar el secreto**

```powershell
cd infra/envs/dev
terraform apply -replace="module.dns.random_password.origin_secret"
```

Expected: se reemplazan `random_password.origin_secret`, el parámetro SSM, la regla de Cloudflare y la CloudFront Function. No copiar la salida a ningún sitio.

- [ ] **Step 3: Forzar el cold start de la API**

```powershell
aws lambda update-function-configuration `
  --function-name imgopt-api-dev `
  --region us-east-1 `
  --description "origin secret rotation 2026-12-05"
```

La Lambda cachea SSM por instancia; sin este paso las instancias calientes siguen con el secreto viejo.

- [ ] **Step 4: Verificar sin imprimir el secreto**

```powershell
$secret = aws ssm get-parameter --name /imgopt/dev/origin/secret --with-decryption --query Parameter.Value --output text
$base = "https://d2cdaudhdipyh.cloudfront.net"

# Sin secreto: 403
curl.exe -sS -o NUL -w "%{http_code}" "$base/api/v1/healthz"

# Con el secreto nuevo: 200 (no imprimir $secret)
curl.exe -sS -o NUL -w "%{http_code}" -H "X-Imgopt-Origin-Auth: $secret" "$base/api/v1/healthz"

# Por Cloudflare: 200
curl.exe -sS -o NUL -w "%{http_code}" "https://imgopt-dev.edwinpacheco.me/api/v1/healthz"
```

Expected: `403`, `200`, `200`. Si CloudFront aún devuelve `403` con el secreto nuevo, esperar la propagación (hasta ~15 min) y repetir; no volver a rotar.

- [ ] **Step 5: Documentar el comando de cold start y commitear**

En `infra/README.md`, sustituir la frase «(for example by redeploying the API or updating the Lambda description)» por el comando exacto del Step 3 con `imgopt-api-dev`.

```powershell
git add infra/README.md
git commit -m "docs(infra): document the origin secret cold start"
```

---

### Task 2: Dejar de publicar el plan de Terraform

**Files:**
- Modify: `.github/workflows/terraform-plan.yml`

**Interfaces:**
- Consumes: `terraform plan -out=tfplan`.
- Produces: log con direcciones y acciones, sin valores; sin `terraform show` en claro ni bloque en `GITHUB_STEP_SUMMARY`.

- [ ] **Step 1: Reemplazar el bloque que imprime el plan**

Sustituir los pasos `Plan dev`, `terraform show ... > plan.txt`, el bloque que escribe en `$GITHUB_STEP_SUMMARY` y el paso `Print the plan` por:

```yaml
      - name: Plan dev
        working-directory: infra/envs/dev
        env:
          CLOUDFLARE_API_TOKEN: ${{ secrets.CLOUDFLARE_API_TOKEN }}
          TF_VAR_cloudflare_account_id: ${{ secrets.CLOUDFLARE_ACCOUNT_ID }}
          TF_VAR_cloudflare_zone_id: ${{ secrets.CLOUDFLARE_ZONE_ID }}
          TF_VAR_alert_email: ${{ vars.ALERT_EMAIL }}
        run: |
          terraform init -input=false \
            -backend-config="bucket=${{ vars.TF_STATE_BUCKET }}" \
            -backend-config="key=envs/dev/terraform.tfstate" \
            -backend-config="region=us-east-1"
          if ! terraform plan -input=false -out=tfplan > plan.log 2>&1; then
            tail -n 80 plan.log
            exit 1
          fi
          terraform show -json tfplan \
            | jq -r '.resource_changes[]? | "\(.address) \(.change.actions | join("/"))"'
```

Esto publica solo `dirección acción` (por ejemplo `module.dns.random_password.origin_secret delete/create`), nunca valores. Si `jq` no estuviera disponible en `ubuntu-latest`, instalarlo en un paso previo; no volver a `terraform show` en texto plano.

- [ ] **Step 2: Verificar el YAML y el diff**

```powershell
gh workflow view terraform-plan.yml --repo EdwinStrong/imgopt
git diff -- .github/workflows/terraform-plan.yml
```

Expected: el workflow sigue teniendo un solo job `plan`, no queda ningún `cat plan.txt` ni `GITHUB_STEP_SUMMARY`, y el diff solo elimina la publicación de valores.

- [ ] **Step 3: Commit**

```powershell
git add .github/workflows/terraform-plan.yml
git commit -m "ci: stop publishing terraform plan values"
```

---

### Task 3: Documentar los riesgos residuales aceptados

**Files:**
- Modify: `infra/README.md`

**Interfaces:**
- Consumes: hallazgos de la auditoría que no se corrigen en este plan.
- Produces: tabla con riesgo, decisión, motivo y condición para revisarlo.

- [ ] **Step 1: Añadir la sección «Riesgos residuales»**

Incluir exactamente estas filas, con la decisión y el disparador de revisión:

| Riesgo | Decisión | Motivo | Revisar cuando |
|---|---|---|---|
| State en SSE-S3, no CMK | Aceptado | El bucket es privado y versionado; una CMK añade una vía de lockout del state | Se exija cifrado con clave gestionada o el state salga del bucket dedicado |
| Sin AWS WAF en CloudFront | Aceptado | Coste fijo y reglas gestionadas; Cloudflare ya filtra el tráfico normal | Haya incidentes de abuso o el presupuesto lo permita |
| CSP completa en `<meta>`, no en header | Aceptado | Los hashes se generan en build; un header estático en CloudFront se desincroniza | Astro permita emitir headers por build o se migre a un servidor |
| Rol OCR con acceso a `ocr/uploads/*` y `outputs/ocr/*` | Aceptado | El worker necesita leer/escribir por job; IAM no filtra por prefijo dinámico | Se pueda usar una sesión STS con policy por job |
| API y OCR sin concurrencia reservada | Aceptado | La cuenta tiene límite 10; reservar dejaría el pool no reservado por debajo del mínimo | Se amplíe la cuota de concurrencia |
| `x-amzn-*` y `via: cloudfront` visibles | Aceptado | Los añade la plataforma; ocultarlos no aporta una barrera real | Se migre a otro edge |

- [ ] **Step 2: Verificar que el README no contiene secretos**

```powershell
Select-String -Path infra/README.md -Pattern "X-Imgopt-Origin-Auth:|origin_secret\s*=|password" -CaseSensitive
```

Expected: solo menciones descriptivas, ningún valor.

- [ ] **Step 3: Commit**

```powershell
git add infra/README.md
git commit -m "docs(infra): record accepted residual risks"
```

---

## Checklist operativo (sin cambios de código)

- [ ] Crear un token de Cloudflare de solo lectura para auditorías (`Zone:Read`, `WAF Read`, `Account Settings:Read`) y usarlo en `.env`; dejar el token de escritura solo en los secrets de CI. Revocar el token actual si se compartió fuera del equipo.
- [ ] Revisar quién puede leer el bucket de state y el rol `AWS_DEPLOY_ROLE_PLAN`; el rol de plan necesita state, pero no SSM ni `cloudfront:GetFunction`.
- [ ] Confirmar que las alertas de AWS Budgets y CloudWatch siguen activas tras la rotación.

## Criterios de aceptación

- El secreto anterior ya no abre CloudFront (`403`); el nuevo sí (`200`).
- El sitio y la API por Cloudflare siguen funcionando tras la propagación.
- El workflow de plan no imprime valores de recursos.
- `infra/README.md` describe la rotación completa y los riesgos aceptados sin contener secretos.
- No se modificó ningún secreto de Turnstile ni la clave privada de CloudFront.

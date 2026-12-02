export const es = {
  htmlLang: "es",
  otherLanguage: { label: "English", href: "/en/", lang: "en" },
  meta: {
    homeTitle: "imgopt — Optimiza tus imágenes sin perder calidad",
    homeDescription:
      "Comprime JPEG, PNG, WebP y AVIF en segundos. Sin registro, sin marcas de agua y con tus archivos eliminados en 24 horas.",
    privacyTitle: "Privacidad — imgopt",
    privacyDescription: "Qué datos trata imgopt, durante cuánto tiempo y con quién se comparten.",
    termsTitle: "Términos de uso — imgopt",
    termsDescription: "Las condiciones de uso del optimizador de imágenes imgopt.",
    notFoundTitle: "Página no encontrada — imgopt",
    notFoundDescription: "La página que buscas no existe.",
  },
  nav: {
    skip: "Saltar al contenido",
    privacy: "Privacidad",
    terms: "Términos",
    github: "GitHub",
    githubLabel: "Ver el código de imgopt en GitHub",
  },
  hero: {
    eyebrow: "Optimizador de imágenes",
    titleBefore: "Tus imágenes,",
    titleAccent: "más ligeras.",
    subtitle:
      "Sube una foto y llévate la versión que necesita la web: JPEG optimizado, AVIF y una miniatura. Sin registro, sin marcas de agua y con borrado automático a las 24 horas.",
    points: ["JPEG, PNG, WebP y AVIF", "Hasta 25 MB y 40 MP", "Descarga en segundos"],
    note: "Sin cuenta. Sin tarjeta. Sin letra pequeña.",
  },
  uploader: {
    eyebrow: "Paso 1",
    title: "Sube tu imagen",
    hint: "Arrastra un archivo o selecciónalo. Máximo 25 MB.",
    choose: "Elegir imagen",
    drop: "o suéltala aquí",
    change: "Cambiar",
    remove: "Quitar",
    submit: "Optimizar imagen",
    verifying: "Verificando…",
    cancel: "Cancelar",
    secure: "Protegido por Cloudflare Turnstile.",
    turnstileError: "La verificación no está disponible. Recarga la página e inténtalo de nuevo.",
    previewAlt: "Vista previa de la imagen seleccionada",
    maxLabel: "JPEG · PNG · WebP · AVIF · 25 MB",
    errors: {
      empty: "Selecciona una imagen primero.",
      type: "Formato no compatible. Usa JPEG, PNG, WebP o AVIF.",
      size: "La imagen supera el límite de 25 MB.",
      captcha: "Completa la verificación para continuar.",
      network: "No se pudo conectar. Revisa tu conexión e inténtalo de nuevo.",
      server: "El servicio no está disponible ahora mismo. Inténtalo en un minuto.",
      rate: "Demasiadas subidas. Espera unos minutos y vuelve a intentarlo.",
      unavailable: "La verificación no está disponible. Inténtalo de nuevo en un minuto.",
      hash: "Tu navegador no puede firmar la subida. Usa HTTPS o un navegador actualizado.",
      expired: "Este trabajo ha caducado. Sube la imagen de nuevo.",
      download: "No se pudo generar la descarga. Inténtalo de nuevo.",
      unknown: "Algo salió mal. Inténtalo de nuevo.",
    },
  },
  progress: {
    title: "Procesando tu imagen",
    queued: "En cola",
    uploading: "Subiendo",
    hint: "Puedes cerrar esta pestaña: el trabajo sigue disponible durante 24 horas.",
    cancel: "Cancelar",
    uploadLabel: "Subiendo imagen",
  },
  stages: {
    downloading: "Descargando",
    validating: "Validando",
    resizing: "Redimensionando",
    encoding: "Codificando variantes",
    uploading: "Subiendo resultados",
    finalizing: "Finalizando",
    done: "Listo",
  },
  results: {
    eyebrow: "Resultado",
    title: "Tu imagen está lista",
    subtitle:
      "Descarga la variante que mejor encaje. Todas están re-codificadas y sin metadatos.",
    source: "Original",
    savings: "{{percent}}% menos",
    download: "Descargar",
    downloadLabel: "Descargar {{name}}",
    expires: "Las variantes se eliminan automáticamente en 24 horas.",
    again: "Optimizar otra imagen",
    failedTitle: "No pudimos procesar la imagen",
    failedBody:
      "Prueba con otra imagen. Si el problema continúa, vuelve a intentarlo en unos minutos.",
    retry: "Empezar de nuevo",
  },
  variants: {
    optimized: "Optimizado",
    avif: "AVIF",
    thumb: "Miniatura 480 px",
  },
  how: {
    eyebrow: "Cómo funciona",
    title: "Tres pasos. Cero fricción.",
    subtitle:
      "La imagen se procesa en AWS, no en tu navegador. Tu conexión solo se usa para subir y descargar.",
    steps: [
      {
        title: "Sube",
        body: "Selecciona una imagen de hasta 25 MB. La validamos en el cliente y otra vez en el servidor.",
      },
      {
        title: "Procesa",
        body: "Un worker en Rust genera JPEG, AVIF y una miniatura de 480 px.",
      },
      {
        title: "Descarga",
        body: "Recibe URLs firmadas de 10 minutos. Los archivos se borran a las 24 horas.",
      },
    ],
    note: "Sin registro, sin historial y sin archivos públicos.",
  },
  footer: {
    tagline: "Imágenes más ligeras, sin perder lo que importa.",
    builtBy: "Diseñado y construido por Edwin Pacheco.",
    source: "Código abierto en GitHub",
    rights: "Todos los derechos reservados.",
  },
  legal: {
    back: "Volver al optimizador",
    updated: "Última actualización: 30 de noviembre de 2026",
    privacyTitle: "Privacidad",
    privacyIntro:
      "imgopt es una herramienta sin cuentas. No pedimos nombre, correo ni teléfono. Esta página explica qué datos se tratan para que la herramienta funcione.",
    privacySections: [
      {
        heading: "Qué datos tratamos",
        body: "La imagen que subes, su tipo, tamaño y dimensiones, y un identificador aleatorio de trabajo. También registramos la dirección IP de forma seudonimizada para aplicar el límite de subidas. No usamos esa IP para identificarte.",
      },
      {
        heading: "Cuánto tiempo se conservan",
        body: "La imagen original y las variantes se eliminan automáticamente en un plazo máximo de 24 horas. Los contadores de límite caducan en dos horas. Los logs técnicos se conservan siete días y no incluyen el contenido de la imagen ni su nombre.",
      },
      {
        heading: "Quién los trata",
        body: "Cloudflare actúa como borde y verifica Turnstile. Amazon Web Services aloja el almacenamiento, la cola y el procesamiento. Ambos son encargados del tratamiento y aplican sus propias medidas de seguridad.",
      },
      {
        heading: "Seguridad",
        body: "Los buckets son privados. Las descargas usan URLs firmadas de diez minutos. El identificador del trabajo es la única credencial y no se indexa. No se sirve el archivo original sin re-codificar.",
      },
      {
        heading: "Tus derechos",
        body: "Como no hay cuentas, no mantenemos un historial asociado a ti. Si necesitas ejercer un derecho de acceso, rectificación o supresión, escribe a hola@edwinpacheco.me indicando la fecha y la hora aproximada de uso.",
      },
      {
        heading: "Cookies y terceros",
        body: "No usamos cookies publicitarias ni analítica invasiva. Cloudflare puede usar cookies estrictamente necesarias para la verificación antiabuso. No vendemos datos ni los compartimos con anunciantes.",
      },
    ],
    termsTitle: "Términos de uso",
    termsIntro:
      "Al usar imgopt aceptas estas condiciones. Si no estás de acuerdo, no uses el servicio.",
    termsSections: [
      {
        heading: "El servicio",
        body: "imgopt optimiza imágenes de forma gratuita y sin garantía de disponibilidad. Puede cambiar, limitarse o interrumpirse en cualquier momento, especialmente si el coste o el abuso se salen de lo previsto.",
      },
      {
        heading: "Uso aceptable",
        body: "Solo puedes subir imágenes sobre las que tengas derechos. Está prohibido subir contenido ilegal, malware, material de abuso, datos personales de terceros sin base legal o archivos diseñados para atacar el servicio.",
      },
      {
        heading: "Límites",
        body: "Cada trabajo admite una imagen de hasta 25 MB, 40 megapíxeles y 12.000 píxeles por lado. Aplicamos límites de frecuencia por IP y podemos bloquear tráfico automatizado.",
      },
      {
        heading: "Propiedad intelectual",
        body: "Conservas todos los derechos sobre tus imágenes. No reclamamos ninguna licencia sobre ellas. El código de imgopt se publica bajo licencia MIT; la marca y el diseño no se incluyen en esa licencia.",
      },
      {
        heading: "Responsabilidad",
        body: "El servicio se ofrece tal cual. No garantizamos que una variante sea adecuada para un uso concreto ni que el ahorro de tamaño sea el esperado. En la medida permitida por la ley, no respondemos de daños indirectos.",
      },
      {
        heading: "Cambios",
        body: "Podemos actualizar estos términos para reflejar cambios técnicos o legales. La fecha de la parte superior indica la versión vigente. El uso continuado después de un cambio implica su aceptación.",
      },
    ],
  },
  notFound: {
    code: "404",
    title: "Esta página no existe.",
    body: "Puede que el enlace haya cambiado o que la página se haya eliminado.",
    back: "Volver al inicio",
  },
};

export type Dictionary = typeof es;

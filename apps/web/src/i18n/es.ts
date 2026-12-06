export const es = {
  htmlLang: "es",
  otherLanguage: { label: "English", href: "/en/", lang: "en" },
  meta: {
    homeTitle: "imgopt — Optimiza imágenes y extrae texto de documentos",
    homeDescription:
      "Convierte fotos a JPEG, AVIF y miniatura para la web, y escaneos a Markdown y JSON. No necesitas cuenta y los archivos se eliminan automáticamente.",
    privacyTitle: "Privacidad — imgopt",
    privacyDescription: "Qué datos trata imgopt, durante cuánto tiempo y con quién se comparten.",
    termsTitle: "Términos de uso — imgopt",
    termsDescription: "Condiciones de uso del optimizador de imágenes y del extractor de texto de imgopt.",
    notFoundTitle: "Página no encontrada — imgopt",
    notFoundDescription: "La página que buscas no existe. Elige una herramienta para continuar.",
  },
  nav: {
    skip: "Saltar al contenido",
    label: "Principal",
    optimize: "Optimizar",
    ocr: "OCR",
    privacy: "Privacidad",
    terms: "Términos",
    github: "GitHub",
    githubLabel: "Ver el código de imgopt en GitHub",
    portfolio: "Portafolio",
    portfolioLabel: "Abrir el portafolio de EdwinStrong en una pestaña nueva",
  },
  hero: {
    titleBefore: "Imágenes más ligeras.",
    titleAccent: "Texto de tus documentos.",
    subtitle:
      "Optimiza fotos para la web y convierte escaneos en Markdown y JSON. No necesitas cuenta, y los archivos se eliminan automáticamente.",
    toolsLabel: "Herramientas",
    optimizeTab: "Optimizar imágenes",
    ocrTab: "Extraer texto",
  },
  home: {
    eyebrow: "Herramientas",
    optimize: {
      title: "Imágenes más ligeras.",
      body: "Convierte fotos a JPEG, AVIF y miniatura para la web. Hasta 25 MB y 40 MP.",
      cta: "Abrir optimizador",
    },
    ocr: {
      title: "Tus documentos, en texto.",
      body: "Convierte PDFs y escaneos en Markdown y JSON, con el texto listo para copiar.",
      cta: "Abrir OCR",
    },
  },
  optimize: {
    metaTitle: "Optimizar imágenes — imgopt",
    metaDescription:
      "Convierte fotos a JPEG, AVIF y miniatura para la web. Sin cuenta, sin marca de agua y sin datos de contacto.",
    hero: {
      titleBefore: "Imágenes",
      titleAccent: "más ligeras.",
      subtitle:
        "Convierte fotos a JPEG, AVIF y una miniatura de 480 px. Sin cuenta, sin marca de agua y sin datos de contacto.",
    },
  },
  specs: {
    title: "Límites de uso",
    items: [
      { value: "25\u00A0MB", label: "por archivo, en ambas herramientas" },
      { value: "40\u00A0MP", label: "por imagen, optimizador" },
      { value: "12.000\u00A0px", label: "por lado, optimizador" },
      { value: "20\u00A0páginas", label: "por documento, OCR" },
      { value: "300\u00A0DPI", label: "al renderizar cada página, OCR" },
      { value: "Sin cuenta", label: "para usar cualquiera de las dos" },
    ],
  },
  what: {
    title: "Qué pasa con tu archivo",
    note: "Descarga los resultados antes de cerrar la pestaña: si la cierras, se pierden. Los detalles de conservación están en Privacidad y Términos.",
    items: [
      {
        title: "Dónde se procesa",
        body: "En la infraestructura de imgopt, en AWS. Cloudflare verifica el formulario con Turnstile antes de aceptar la subida.",
      },
      {
        title: "Qué datos se piden",
        body: "Solo el archivo, su tipo y su tamaño. No se piden datos de contacto. Para aplicar límites de uso se guarda una IP seudonimizada.",
      },
      {
        title: "Cuánto tiempo se guarda",
        body: "Se elimina automáticamente. El plazo exacto está en Privacidad.",
      },
      {
        title: "Quién puede descargarlo",
        body: "Quien tenga el enlace del trabajo. Las descargas usan enlaces firmados que caducan en 10 minutos.",
      },
    ],
  },
  examples: {
    title: "Qué recibes",
    optimizer: {
      title: "Optimizador",
      caption:
        "Imagen de prueba del proyecto. El original es un PNG de 320 × 240 px y 243 KB. Aquí sirve como entrada de ejemplo.",
      alt: "Imagen de prueba con franjas diagonales de colores",
      outputs: ["JPEG optimizado", "AVIF", "Miniatura de 480 px"],
    },
    ocr: {
      title: "Extracción de texto",
      caption:
        "Muestra con el PDF de prueba del proyecto. No es la salida de un trabajo real.",
      markdown:
        "# CONSTITUCION ESPANOLA\n\nArticulo 1. La Nacion espanola es un Estado social y democratico de Derecho.\n\nLa soberania nacional reside en el pueblo espanol, del que emanan los poderes.",
      outputs: ["Markdown para leer", "JSON para procesar"],
    },
  },
  faq: {
    title: "Preguntas frecuentes",
    items: [
      {
        q: "¿Necesito una cuenta?",
        a: "No. Subes el archivo, esperas el resultado y lo descargas. No hay registro ni inicio de sesión.",
      },
      {
        q: "¿Cuánto tiempo se guardan mis archivos?",
        a: "Se eliminan automáticamente. El plazo exacto está en Privacidad.",
      },
      {
        q: "¿Las imágenes llevan marca de agua?",
        a: "No. imgopt no añade marcas de agua a las imágenes.",
      },
      {
        q: "¿Dónde se procesa el OCR?",
        a: "En la infraestructura de imgopt, en AWS, con un modelo de reconocimiento abierto que ejecuta imgopt. Ningún proveedor externo de OCR recibe el documento.",
      },
      {
        q: "¿Cuáles son los límites?",
        a: "Cada archivo pesa como máximo 25 MB. El optimizador admite hasta 40 MP y 12.000 px por lado. El OCR admite hasta 20 páginas, renderizadas a 300 DPI.",
      },
      {
        q: "¿Es gratis?",
        a: "Sí. Se ofrece sin garantía de disponibilidad, según las condiciones de uso.",
      },
    ],
  },
  cta: {
    title: "Empieza con la imagen o el documento que necesitas.",
    optimize: "Optimizar una imagen",
    ocr: "Extraer texto de un documento",
  },
  footer: {
    tagline: "Optimiza imágenes y extrae texto de documentos.",
    builtBy: "Diseñado y construido por EdwinStrong.",
    source: "Código abierto en GitHub",
    rights: "Todos los derechos reservados.",
    legal: "Legal",
  },
  legal: {
    back: "Volver al inicio",
    updated: "Última actualización: 5 de diciembre de 2026",
    privacyTitle: "Privacidad",
    privacyIntro:
      "imgopt es una herramienta sin cuentas. No pedimos nombre, correo ni teléfono. Esta página explica qué datos se tratan para que las herramientas funcionen.",
    privacySections: [
      {
        heading: "Qué datos tratamos",
        body: "La imagen que subes, su tipo, tamaño y dimensiones, y un identificador aleatorio de trabajo. También registramos la dirección IP de forma seudonimizada para aplicar el límite de subidas. No usamos esa IP para identificarte.",
      },
      {
        heading: "Cuánto tiempo se conservan",
        body: "El archivo original y sus variantes, o el documento y sus resultados, se eliminan automáticamente en un plazo máximo de 72 horas. Ese plazo incluye el redondeo diario del borrado automático. Los contadores de límite caducan en dos horas. Los logs técnicos se conservan siete días y no incluyen el contenido de la imagen ni su nombre.",
      },
      {
        heading: "Quién los trata",
        body: "Cloudflare actúa como borde y verifica Turnstile. Amazon Web Services aloja el almacenamiento, la cola y el procesamiento, incluido el OCR, que se ejecuta en la infraestructura de imgopt sin proveedores externos de OCR. Ambos son encargados del tratamiento y aplican sus propias medidas de seguridad.",
      },
      {
        heading: "Seguridad",
        body: "Los buckets son privados. Las descargas usan URLs firmadas de diez minutos. El token de acceso del trabajo es la única credencial y no se indexa. No se sirve el archivo original sin re-codificar.",
      },
      {
        heading: "Tus derechos",
        body: "Como no hay cuentas, no mantenemos un historial asociado a ti. Si necesitas ejercer un derecho de acceso, rectificación o supresión, escribe a edwinpacheco888@gmail.com indicando la fecha y la hora aproximada de uso.",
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
        body: "imgopt optimiza imágenes y extrae texto de documentos de forma gratuita y sin garantía de disponibilidad. Puede cambiar, limitarse o interrumpirse en cualquier momento, especialmente si el coste o el abuso se salen de lo previsto.",
      },
      {
        heading: "Uso aceptable",
        body: "Solo puedes subir imágenes o documentos sobre los que tengas derechos. Está prohibido subir contenido ilegal, malware, material de abuso, datos personales de terceros sin base legal o archivos diseñados para atacar el servicio.",
      },
      {
        heading: "Límites",
        body: "Cada trabajo del optimizador admite una imagen de hasta 25 MiB, 40 megapíxeles y 12.000 píxeles por lado. Cada trabajo de OCR admite un documento de hasta 25 MiB y 20 páginas, renderizadas a 300 DPI. Aplicamos límites de frecuencia por IP y podemos bloquear tráfico automatizado.",
      },
      {
        heading: "Conservación y disponibilidad",
        body: "Los archivos y los resultados se eliminan automáticamente en un plazo máximo de 72 horas. No garantizamos que los resultados sigan accesibles después de salir de la página o de recargarla. Descarga cada resultado antes de cerrarla.",
      },
      {
        heading: "Propiedad intelectual",
        body: "Conservas todos los derechos sobre tus imágenes y documentos. No reclamamos ninguna licencia sobre ellos. El código de imgopt se publica bajo licencia MIT; la marca y el diseño no se incluyen en esa licencia.",
      },
      {
        heading: "Responsabilidad",
        body: "El servicio se ofrece tal cual. No garantizamos que una variante o un texto extraído sea adecuado para un uso concreto ni que el ahorro de tamaño sea el esperado. En la medida permitida por la ley, no respondemos de daños indirectos.",
      },
      {
        heading: "Cambios",
        body: "Podemos actualizar estos términos para reflejar cambios técnicos o legales. La fecha de la parte superior indica la versión vigente. El uso continuado después de un cambio implica su aceptación.",
      },
    ],
  },
  notFound: {
    code: "404",
    title: "Página no encontrada",
    body: "El enlace puede haber cambiado o la página ya no existe. Estas son las herramientas:",
    optimize: "Optimizar imágenes",
    ocr: "Extraer texto",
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
    noscript: "El optimizador necesita JavaScript para subir y procesar la imagen.",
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
    hint: "Si recargas esta pestaña, el trabajo se recupera. Si la cierras, el resultado se pierde.",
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
    subtitle: "Descarga la variante que mejor encaje. Todas están recodificadas.",
    source: "Original",
    fullSize: "Tamaño completo",
    compareLabel: "Arrastra para comparar la imagen original y la optimizada",
    compareOriginalAlt: "La imagen original",
    compareOptimizedAlt: "La imagen optimizada",
    savings: "{{percent}}% menos",
    download: "Descargar",
    downloadLabel: "Descargar {{name}}",
    expires: "Las variantes se eliminan automáticamente. Descárgalas antes de salir de esta página.",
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
  ocr: {
    metaTitle: "Extraer texto de documentos — imgopt",
    metaDescription:
      "Convierte PDFs escaneados, PNG y JPEG en Markdown y JSON. OCR propio, ejecutado en la infraestructura de imgopt, sin proveedores externos de OCR.",
    hero: {
      titleBefore: "Tus documentos,",
      titleAccent: "en texto.",
      subtitle:
        "Sube un PDF escaneado, un PNG o un JPEG y descarga el texto en Markdown o JSON. El reconocimiento se ejecuta en la infraestructura de imgopt, en AWS, con OCR propio y sin proveedores externos de OCR.",
    },
    specs: {
      title: "Límites de uso",
      items: [
        { value: "25\u00A0MB", label: "por archivo" },
        { value: "20\u00A0páginas", label: "por documento" },
        { value: "300\u00A0DPI", label: "al renderizar cada página" },
        { value: "PDF, PNG, JPEG", label: "formatos admitidos" },
        { value: "Markdown y JSON", label: "formatos de salida" },
        { value: "Sin cuenta", label: "para usar la herramienta" },
      ],
    },
    how: {
      title: "Cómo se procesa tu documento",
      steps: [
        {
          title: "Sube el documento",
          body: "PDF, PNG o JPEG de hasta 25 MB y 20 páginas. El tipo y el tamaño se comprueban antes de empezar la subida y otra vez en el servidor.",
        },
        {
          title: "Reconocimiento del texto",
          body: "Los PDF con capa de texto usan ese texto. Las páginas escaneadas se renderizan a 300 DPI y el OCR de imgopt las reconoce.",
        },
        {
          title: "Descarga el resultado",
          body: "Markdown para leerlo y JSON para procesarlo. Descárgalo antes de salir de la página.",
        },
      ],
    },
    where: {
      title: "Dónde se procesa",
      body: "En la infraestructura de imgopt, en AWS. Ningún proveedor externo de OCR recibe el documento. Cloudflare verifica el formulario con Turnstile.",
    },
    sample: {
      title: "Así se ve el resultado",
      caption: "Muestra con el PDF de prueba del proyecto. No es la salida de un trabajo real.",
    },
    faq: {
      title: "Preguntas frecuentes",
      items: [
        {
          q: "¿Mi PDF tiene que estar escaneado?",
          a: "No. Si el PDF ya tiene capa de texto, usamos ese texto. El OCR solo trabaja en las páginas que lo necesitan.",
        },
        {
          q: "¿Qué pasa si mi documento tiene más de 20 páginas?",
          a: "Divídelo en partes de hasta 20 páginas y procesa cada una por separado.",
        },
        {
          q: "¿Se guardan los resultados?",
          a: "Se eliminan automáticamente. Si cierras la pestaña, pierdes el resultado: descárgalo antes. Si recargas, el trabajo se recupera.",
        },
        {
          q: "¿El texto es exacto?",
          a: "Depende de la calidad del escaneo. Revisa el texto antes de usarlo, sobre todo si el escaneo está borroso.",
        },
        {
          q: "¿Qué contienen el Markdown y el JSON?",
          a: "El Markdown tiene un encabezado por página en los documentos de varias páginas. El JSON incluye el texto de cada página y, en las páginas escaneadas, su confianza.",
        },
        {
          q: "¿Qué modelo usa el OCR?",
          a: "Un modelo de reconocimiento abierto que ejecuta imgopt en AWS. Ningún proveedor externo de OCR recibe el documento.",
        },
      ],
    },
    uploader: {
      eyebrow: "Paso 1",
      title: "Sube tu documento",
      hint: "Arrastra un PDF, PNG o JPEG. Máximo 25 MB y 20 páginas.",
      choose: "Elegir documento",
      drop: "o suéltalo aquí",
      change: "Cambiar",
      remove: "Quitar",
      submit: "Extraer texto",
      verifying: "Verificando…",
      secure: "Protegido por Cloudflare Turnstile.",
      turnstileError:
        "La verificación no está disponible. Recarga la página e inténtalo de nuevo.",
      maxLabel: "PDF · PNG · JPEG · 25 MB",
      noscript: "Extraer el texto necesita JavaScript para subir y procesar el documento.",
      errors: {
        empty: "Selecciona un documento primero.",
        type: "Formato no compatible. Usa PDF, PNG o JPEG.",
        size: "El documento supera el límite de 25 MB.",
        captcha: "Completa la verificación para continuar.",
        network: "No se pudo conectar. Revisa tu conexión e inténtalo de nuevo.",
        server: "El servicio no está disponible ahora mismo. Inténtalo en un minuto.",
        rate: "Demasiadas subidas. Espera unos minutos y vuelve a intentarlo.",
        unavailable: "La verificación no está disponible. Inténtalo de nuevo en un minuto.",
        expired: "Este trabajo ha caducado. Sube el documento de nuevo.",
        download: "No se pudo generar la descarga. Inténtalo de nuevo.",
        unknown: "Algo salió mal. Inténtalo de nuevo.",
      },
    },
    progress: {
      title: "Reconociendo tu documento",
      hint: "Puedes recargar esta pestaña: el trabajo se recupera. Si la cierras, el resultado se pierde.",
      resuming: "Recuperando el trabajo…",
      uploadLabel: "Subiendo documento",
      cancel: "Cancelar",
    },
    stages: {
      downloading: "Descargando",
      validating: "Validando",
      rendering: "Renderizando páginas",
      recognizing: "Reconociendo texto",
      uploading: "Subiendo resultados",
      finalizing: "Finalizando",
      done: "Listo",
    },
    results: {
      eyebrow: "Resultado",
      title: "Tu documento está listo",
      subtitle:
        "Copia el texto o descarga el Markdown para leerlo y el JSON para procesarlo.",
      pages: "{{count}} páginas",
      pagesLabel: "Páginas",
      confidence: "Confianza {{percent}}%",
      confidenceLabel: "Confianza",
      confidenceNotApplicable: "No aplica a este documento",
      markdown: "Markdown",
      json: "JSON",
      textTitle: "Texto extraído",
      textLoading: "Cargando el texto…",
      textError: "No pudimos mostrar el texto. Descarga el Markdown para leerlo.",
      copy: "Copiar texto",
      copied: "Copiado",
      copyError: "No se pudo copiar. Selecciona el texto y cópialo manualmente.",
      downloading: "Descargando…",
      download: "Descargar {{name}}",
      expires:
        "Los archivos se eliminan automáticamente. Descárgalos antes de cerrar la pestaña.",
      again: "Procesar otro documento",
      failedTitle: "No pudimos procesar el documento",
      failedBody:
        "Prueba con otro archivo. Si el problema continúa, vuelve a intentarlo en unos minutos.",
      retry: "Empezar de nuevo",
    },
  },
};

export type Dictionary = typeof es;

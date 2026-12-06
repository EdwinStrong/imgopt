import type { Dictionary } from "./es";

export const en: Dictionary = {
  htmlLang: "en",
  otherLanguage: { label: "Español", href: "/es/", lang: "es" },
  meta: {
    homeTitle: "imgopt — Optimize images and extract text from documents",
    homeDescription:
      "Turn photos into JPEG, AVIF and thumbnails for the web, and scans into Markdown and JSON. No account needed, and files are deleted automatically.",
    privacyTitle: "Privacy — imgopt",
    privacyDescription: "What data imgopt processes, for how long, and who it is shared with.",
    termsTitle: "Terms of use — imgopt",
    termsDescription: "Terms for the imgopt image optimizer and text extractor.",
    notFoundTitle: "Page not found — imgopt",
    notFoundDescription: "The page you are looking for does not exist. Choose a tool to continue.",
  },
  nav: {
    skip: "Skip to content",
    label: "Primary",
    optimize: "Optimize",
    ocr: "OCR",
    privacy: "Privacy",
    terms: "Terms",
    github: "GitHub",
    githubLabel: "View imgopt source on GitHub",
    portfolio: "Portfolio",
    portfolioLabel: "Open EdwinStrong's portfolio in a new tab",
  },
  hero: {
    titleBefore: "Lighter images.",
    titleAccent: "Text from your documents.",
    subtitle:
      "Optimize photos for the web and turn scans into Markdown and JSON. You do not need an account, and files are deleted automatically.",
    toolsLabel: "Tools",
    optimizeTab: "Optimize images",
    ocrTab: "Extract text",
  },
  home: {
    eyebrow: "Tools",
    optimize: {
      title: "Lighter images.",
      body: "Turn photos into JPEG, AVIF and a thumbnail for the web. Up to 25 MB and 40 MP.",
      cta: "Open optimizer",
    },
    ocr: {
      title: "Your documents, as text.",
      body: "Turn PDFs and scans into Markdown and JSON, with the text ready to copy.",
      cta: "Open OCR",
    },
  },
  optimize: {
    metaTitle: "Optimize images — imgopt",
    metaDescription:
      "Turn photos into JPEG, AVIF and a thumbnail for the web. No account, no watermark and no contact details.",
    hero: {
      titleBefore: "Lighter",
      titleAccent: "images.",
      subtitle:
        "Turn photos into JPEG, AVIF and a 480 px thumbnail. No account, no watermark and no contact details.",
    },
  },
  specs: {
    title: "Usage limits",
    items: [
      { value: "25\u00A0MB", label: "per file, in both tools" },
      { value: "40\u00A0MP", label: "per image, optimizer" },
      { value: "12,000\u00A0px", label: "per side, optimizer" },
      { value: "20\u00A0pages", label: "per document, OCR" },
      { value: "300\u00A0DPI", label: "when rendering each page, OCR" },
      { value: "No account", label: "needed to use either tool" },
    ],
  },
  what: {
    title: "What happens to your file",
    note: "Download your results before you close the tab: if you close it, they are lost. Retention details are in Privacy and Terms.",
    items: [
      {
        title: "Where it is processed",
        body: "On imgopt’s infrastructure on AWS. Cloudflare checks the form with Turnstile before it accepts an upload.",
      },
      {
        title: "What data is requested",
        body: "Only the file, its type and its size. No contact details are requested. To enforce usage limits, a pseudonymized IP address is stored.",
      },
      {
        title: "How long it is kept",
        body: "It is deleted automatically. Privacy has the exact period.",
      },
      {
        title: "Who can download it",
        body: "Anyone with the job link. Downloads use signed links that expire after 10 minutes.",
      },
    ],
  },
  examples: {
    title: "What you get",
    optimizer: {
      title: "Optimizer",
      caption:
        "Test image from the project. The original is a 320 × 240 px PNG of 243 KB. Here it serves as sample input.",
      alt: "Test image with diagonal bands of colour",
      outputs: ["Optimized JPEG", "AVIF", "480 px thumbnail"],
    },
    ocr: {
      title: "Text extraction",
      caption: "Sample from the project’s test PDF. It is not the output of a real job.",
      markdown:
        "# CONSTITUCION ESPANOLA\n\nArticulo 1. La Nacion espanola es un Estado social y democratico de Derecho.\n\nLa soberania nacional reside en el pueblo espanol, del que emanan los poderes.",
      outputs: ["Markdown to read", "JSON to process"],
    },
  },
  faq: {
    title: "Frequently asked questions",
    items: [
      {
        q: "Do I need an account?",
        a: "No. Upload the file, wait for the result and download it. There is no sign-up or login.",
      },
      {
        q: "How long are my files kept?",
        a: "They are deleted automatically. Privacy has the exact period.",
      },
      {
        q: "Do images get a watermark?",
        a: "No. imgopt does not add watermarks to images.",
      },
      {
        q: "Where is OCR processed?",
        a: "On imgopt’s infrastructure on AWS, using an open recognition model that imgopt runs itself. No external OCR provider receives the document.",
      },
      {
        q: "What are the limits?",
        a: "Each file can be up to 25 MB. The optimizer accepts up to 40 MP and 12,000 px per side. OCR accepts up to 20 pages, rendered at 300 DPI.",
      },
      {
        q: "Is it free?",
        a: "Yes. It is offered without any availability guarantee, under the terms of use.",
      },
    ],
  },
  cta: {
    title: "Start with the image or document you need.",
    optimize: "Optimize an image",
    ocr: "Extract text from a document",
  },
  footer: {
    tagline: "Optimize images and extract text from documents.",
    builtBy: "Designed and built by EdwinStrong.",
    source: "Open source on GitHub",
    rights: "All rights reserved.",
    legal: "Legal",
  },
  legal: {
    back: "Back to home",
    updated: "Last updated: December 5, 2026",
    privacyTitle: "Privacy",
    privacyIntro:
      "imgopt is a tool without accounts. We do not ask for your name, email or phone number. This page explains what data is processed to make the tools work.",
    privacySections: [
      {
        heading: "What we process",
        body: "The image you upload, its type, size and dimensions, and a random job identifier. We also record a pseudonymized IP address to enforce upload limits. We do not use that address to identify you.",
      },
      {
        heading: "How long we keep it",
        body: "The original file and its variants, or the document and its results, are deleted automatically within 72 hours at most. That period includes the daily rounding of automatic deletion. Rate-limit counters expire after two hours. Technical logs are kept for seven days and never include image or document content or filenames.",
      },
      {
        heading: "Who processes it",
        body: "Cloudflare provides the edge and verifies Turnstile. Amazon Web Services hosts storage, queuing and processing, including OCR, which runs on imgopt’s infrastructure with no external OCR providers. Both act as data processors and apply their own security measures.",
      },
      {
        heading: "Security",
        body: "Buckets are private. Downloads use signed URLs valid for ten minutes. The job access token is the only credential and is not indexed. The original file is never served without re-encoding.",
      },
      {
        heading: "Your rights",
        body: "Because there are no accounts, we do not keep a history linked to you. To exercise an access, rectification or erasure right, email edwinpacheco888@gmail.com with the approximate date and time of use.",
      },
      {
        heading: "Cookies and third parties",
        body: "We do not use advertising cookies or invasive analytics. Cloudflare may use strictly necessary cookies for anti-abuse verification. We do not sell data or share it with advertisers.",
      },
    ],
    termsTitle: "Terms of use",
    termsIntro: "By using imgopt you accept these terms. If you do not agree, do not use the service.",
    termsSections: [
      {
        heading: "The service",
        body: "imgopt optimizes images and extracts text from documents for free and without any availability guarantee. It may change, be limited or be interrupted at any time, especially if cost or abuse exceeds what the project can sustain.",
      },
      {
        heading: "Acceptable use",
        body: "You may only upload images or documents you have the rights to use. Uploading illegal content, malware, abuse material, third-party personal data without a legal basis, or files designed to attack the service is prohibited.",
      },
      {
        heading: "Limits",
        body: "Each optimizer job accepts one image up to 25 MiB, 40 megapixels and 12,000 pixels per side. Each OCR job accepts one document up to 25 MiB and 20 pages, rendered at 300 DPI. We apply per-IP rate limits and may block automated traffic.",
      },
      {
        heading: "Retention and availability",
        body: "Files and results are deleted automatically within 72 hours at most. We do not guarantee that results remain accessible after you leave the page or reload it. Download each result before you close the page.",
      },
      {
        heading: "Intellectual property",
        body: "You keep all rights to your images and documents. We claim no license over them. The imgopt source code is released under the MIT license; the brand and design are not covered by that license.",
      },
      {
        heading: "Liability",
        body: "The service is provided as is. We do not guarantee that a variant or extracted text suits a particular use or that the size savings match your expectations. To the extent permitted by law, we are not liable for indirect damages.",
      },
      {
        heading: "Changes",
        body: "We may update these terms to reflect technical or legal changes. The date at the top indicates the current version. Continued use after a change means you accept it.",
      },
    ],
  },
  notFound: {
    code: "404",
    title: "Page not found",
    body: "The link may have changed or the page may no longer exist. These are the tools:",
    optimize: "Optimize images",
    ocr: "Extract text",
  },
  uploader: {
    eyebrow: "Step 1",
    title: "Upload your image",
    hint: "Drag a file here or choose one. 25 MB maximum.",
    choose: "Choose image",
    drop: "or drop it here",
    change: "Change",
    remove: "Remove",
    submit: "Optimize image",
    verifying: "Verifying…",
    cancel: "Cancel",
    secure: "Protected by Cloudflare Turnstile.",
    turnstileError: "Verification is unavailable. Reload the page and try again.",
    previewAlt: "Preview of the selected image",
    maxLabel: "JPEG · PNG · WebP · AVIF · 25 MB",
    noscript: "The optimizer needs JavaScript to upload and process the image.",
    errors: {
      empty: "Choose an image first.",
      type: "Unsupported format. Use JPEG, PNG, WebP or AVIF.",
      size: "The image is larger than the 25 MB limit.",
      captcha: "Complete the verification to continue.",
      network: "Could not connect. Check your connection and try again.",
      server: "The service is unavailable right now. Try again in a minute.",
      rate: "Too many uploads. Wait a few minutes and try again.",
      unavailable: "Verification is unavailable. Try again in a minute.",
      hash: "Your browser cannot sign the upload. Use HTTPS or a recent browser.",
      expired: "This job has expired. Upload the image again.",
      download: "Could not create the download. Try again.",
      unknown: "Something went wrong. Try again.",
    },
  },
  progress: {
    title: "Processing your image",
    queued: "Queued",
    uploading: "Uploading",
    hint: "If you reload this tab, the job resumes. If you close it, the result is lost.",
    cancel: "Cancel",
    uploadLabel: "Uploading image",
  },
  stages: {
    downloading: "Downloading",
    validating: "Validating",
    resizing: "Resizing",
    encoding: "Encoding variants",
    uploading: "Uploading results",
    finalizing: "Finalizing",
    done: "Done",
  },
  results: {
    eyebrow: "Result",
    title: "Your image is ready",
    subtitle: "Download the variant that fits best. All of them are re-encoded.",
    source: "Original",
    fullSize: "Full size",
    compareLabel: "Drag to compare the original and the optimized image",
    compareOriginalAlt: "The original image",
    compareOptimizedAlt: "The optimized image",
    savings: "{{percent}}% smaller",
    download: "Download",
    downloadLabel: "Download {{name}}",
    expires: "Variants are deleted automatically. Download them before you leave this page.",
    again: "Optimize another image",
    failedTitle: "We could not process the image",
    failedBody: "Try another image. If the issue continues, try again in a few minutes.",
    retry: "Start over",
  },
  variants: {
    optimized: "Optimized",
    avif: "AVIF",
    thumb: "480 px thumbnail",
  },
  ocr: {
    metaTitle: "Extract text from documents — imgopt",
    metaDescription:
      "Turn scanned PDFs, PNG and JPEG files into Markdown and JSON. imgopt’s own OCR runs on its infrastructure, with no external OCR providers.",
    hero: {
      titleBefore: "Your documents,",
      titleAccent: "as text.",
      subtitle:
        "Upload a scanned PDF, PNG or JPEG and download the text as Markdown or JSON. Recognition runs on imgopt’s AWS infrastructure with imgopt’s own OCR, and no external OCR provider receives the document.",
    },
    specs: {
      title: "Usage limits",
      items: [
        { value: "25\u00A0MB", label: "per file" },
        { value: "20\u00A0pages", label: "per document" },
        { value: "300\u00A0DPI", label: "when rendering each page" },
        { value: "PDF, PNG, JPEG", label: "accepted formats" },
        { value: "Markdown and JSON", label: "output formats" },
        { value: "No account", label: "needed to use the tool" },
      ],
    },
    how: {
      title: "How your document is processed",
      steps: [
        {
          title: "Upload the document",
          body: "PDF, PNG or JPEG up to 25 MB and 20 pages. The type and size are checked before the upload starts and again on the server.",
        },
        {
          title: "Text recognition",
          body: "PDFs with a text layer use that text. Scanned pages are rendered at 300 DPI and recognized with imgopt’s own OCR.",
        },
        {
          title: "Download the result",
          body: "Markdown to read and JSON to process. Download it before you leave the page.",
        },
      ],
    },
    where: {
      title: "Where it is processed",
      body: "On imgopt’s infrastructure on AWS. No external OCR provider receives the document. Cloudflare checks the form with Turnstile.",
    },
    sample: {
      title: "What the result looks like",
      caption: "Sample from the project’s test PDF. It is not the output of a real job.",
    },
    faq: {
      title: "Frequently asked questions",
      items: [
        {
          q: "Does my PDF have to be scanned?",
          a: "No. If the PDF already has a text layer, that text is used. OCR only runs on the pages that need it.",
        },
        {
          q: "What if my document has more than 20 pages?",
          a: "Split it into parts of up to 20 pages and process each part separately.",
        },
        {
          q: "Are the results saved?",
          a: "They are deleted automatically. If you close the tab, you lose the result, so download it first. If you reload, the job is recovered.",
        },
        {
          q: "Is the text exact?",
          a: "It depends on the scan quality. Check the text before you use it, especially if the scan is blurry.",
        },
        {
          q: "What do the Markdown and JSON contain?",
          a: "Multi-page Markdown has one heading per page. The JSON includes the text of each page and, for scanned pages, a confidence score.",
        },
        {
          q: "Which model does the OCR use?",
          a: "An open recognition model that imgopt runs on AWS. No external OCR provider receives the document.",
        },
      ],
    },
    uploader: {
      eyebrow: "Step 1",
      title: "Upload your document",
      hint: "Drop a PDF, PNG or JPEG. Maximum 25 MB and 20 pages.",
      choose: "Choose document",
      drop: "or drop it here",
      change: "Change",
      remove: "Remove",
      submit: "Extract text",
      verifying: "Verifying…",
      secure: "Protected by Cloudflare Turnstile.",
      turnstileError: "Verification is unavailable. Reload the page and try again.",
      maxLabel: "PDF · PNG · JPEG · 25 MB",
      noscript: "Extracting text needs JavaScript to upload and process the document.",
      errors: {
        empty: "Select a document first.",
        type: "Unsupported format. Use PDF, PNG or JPEG.",
        size: "The document exceeds the 25 MB limit.",
        captcha: "Complete the verification to continue.",
        network: "Could not connect. Check your connection and try again.",
        server: "The service is unavailable right now. Try again in a minute.",
        rate: "Too many uploads. Wait a few minutes and try again.",
        unavailable: "Verification is unavailable. Try again in a minute.",
        expired: "This job expired. Upload the document again.",
        download: "Could not generate the download. Try again.",
        unknown: "Something went wrong. Try again.",
      },
    },
    progress: {
      title: "Recognizing your document",
      hint: "You can reload this tab: the job is recovered. If you close it, the result is lost.",
      resuming: "Restoring the job…",
      uploadLabel: "Uploading document",
      cancel: "Cancel",
    },
    stages: {
      downloading: "Downloading",
      validating: "Validating",
      rendering: "Rendering pages",
      recognizing: "Recognizing text",
      uploading: "Uploading results",
      finalizing: "Finalizing",
      done: "Done",
    },
    results: {
      eyebrow: "Result",
      title: "Your document is ready",
      subtitle:
        "Copy the text or download Markdown to read it and JSON to process it.",
      pages: "{{count}} pages",
      pagesLabel: "Pages",
      confidence: "{{percent}}% confidence",
      confidenceLabel: "Confidence",
      confidenceNotApplicable: "Not applicable to this document",
      markdown: "Markdown",
      json: "JSON",
      textTitle: "Extracted text",
      textLoading: "Loading the text…",
      textError: "We could not show the text. Download the Markdown to read it.",
      copy: "Copy text",
      copied: "Copied",
      copyError: "Could not copy. Select the text and copy it manually.",
      downloading: "Downloading…",
      download: "Download {{name}}",
      expires: "Files are deleted automatically. Download them before you close the tab.",
      again: "Process another document",
      failedTitle: "We could not process the document",
      failedBody: "Try another file. If the issue continues, try again in a few minutes.",
      retry: "Start over",
    },
  },
};

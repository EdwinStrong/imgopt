import type { Dictionary } from "./es";

export const en: Dictionary = {
  htmlLang: "en",
  otherLanguage: { label: "Español", href: "/es/", lang: "es" },
  meta: {
    homeTitle: "imgopt — Optimize images without losing quality",
    homeDescription:
      "Compress JPEG, PNG, WebP and AVIF in seconds. No sign-up, no watermarks, and your files are deleted after 24 hours.",
    privacyTitle: "Privacy — imgopt",
    privacyDescription: "What data imgopt processes, for how long, and who it is shared with.",
    termsTitle: "Terms of use — imgopt",
    termsDescription: "The terms that apply to the imgopt image optimizer.",
    notFoundTitle: "Page not found — imgopt",
    notFoundDescription: "The page you are looking for does not exist.",
  },
  nav: {
    skip: "Skip to content",
    privacy: "Privacy",
    terms: "Terms",
    github: "GitHub",
    githubLabel: "View imgopt source on GitHub",
  },
  hero: {
    eyebrow: "Image optimizer",
    titleBefore: "Your images,",
    titleAccent: "lighter.",
    subtitle:
      "Upload a photo and download the version the web needs: optimized JPEG, AVIF and a thumbnail. No sign-up, no watermarks, and automatic deletion after 24 hours.",
    points: ["JPEG, PNG, WebP and AVIF", "Up to 25 MB and 40 MP", "Download in seconds"],
    note: "No account. No card. No fine print.",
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
    hint: "You can close this tab: the job stays available for 24 hours.",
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
    subtitle: "Download the variant that fits best. All of them are re-encoded without metadata.",
    source: "Original",
    savings: "{{percent}}% smaller",
    download: "Download",
    downloadLabel: "Download {{name}}",
    expires: "Variants are deleted automatically after 24 hours.",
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
  how: {
    eyebrow: "How it works",
    title: "Three steps. Zero friction.",
    subtitle:
      "Images are processed on AWS, not in your browser. Your connection is only used to upload and download.",
    steps: [
      {
        title: "Upload",
        body: "Pick an image up to 25 MB. We validate it in the browser and again on the server.",
      },
      {
        title: "Process",
        body: "A Rust worker generates JPEG, AVIF and a 480 px thumbnail.",
      },
      {
        title: "Download",
        body: "Get signed URLs valid for 10 minutes. Files are deleted after 24 hours.",
      },
    ],
    note: "No sign-up, no history, no public files.",
  },
  footer: {
    tagline: "Lighter images, without losing what matters.",
    builtBy: "Designed and built by Edwin Pacheco.",
    source: "Open source on GitHub",
    rights: "All rights reserved.",
  },
  legal: {
    back: "Back to the optimizer",
    updated: "Last updated: November 30, 2026",
    privacyTitle: "Privacy",
    privacyIntro:
      "imgopt is a tool without accounts. We do not ask for your name, email or phone number. This page explains what data is processed to make the tool work.",
    privacySections: [
      {
        heading: "What we process",
        body: "The image you upload, its type, size and dimensions, and a random job identifier. We also record a pseudonymized IP address to enforce upload limits. We do not use that address to identify you.",
      },
      {
        heading: "How long we keep it",
        body: "The original image and the variants are deleted automatically within 24 hours. Rate-limit counters expire after two hours. Technical logs are kept for seven days and never include image content or filenames.",
      },
      {
        heading: "Who processes it",
        body: "Cloudflare provides the edge and verifies Turnstile. Amazon Web Services hosts storage, queuing and processing. Both act as data processors and apply their own security measures.",
      },
      {
        heading: "Security",
        body: "Buckets are private. Downloads use signed URLs valid for ten minutes. The job identifier is the only credential and is not indexed. The original file is never served without re-encoding.",
      },
      {
        heading: "Your rights",
        body: "Because there are no accounts, we do not keep a history linked to you. To exercise an access, rectification or erasure right, email hola@edwinpacheco.me with the approximate date and time of use.",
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
        body: "imgopt optimizes images for free and without any availability guarantee. It may change, be limited or be interrupted at any time, especially if cost or abuse exceeds what the project can sustain.",
      },
      {
        heading: "Acceptable use",
        body: "You may only upload images you have the rights to use. Uploading illegal content, malware, abuse material, third-party personal data without a legal basis, or files designed to attack the service is prohibited.",
      },
      {
        heading: "Limits",
        body: "Each job accepts one image up to 25 MB, 40 megapixels and 12,000 pixels per side. We apply per-IP rate limits and may block automated traffic.",
      },
      {
        heading: "Intellectual property",
        body: "You keep all rights to your images. We claim no license over them. The imgopt source code is released under the MIT license; the brand and design are not covered by that license.",
      },
      {
        heading: "Liability",
        body: "The service is provided as is. We do not guarantee that a variant suits a particular use or that the size savings match your expectations. To the extent permitted by law, we are not liable for indirect damages.",
      },
      {
        heading: "Changes",
        body: "We may update these terms to reflect technical or legal changes. The date at the top indicates the current version. Continued use after a change means you accept it.",
      },
    ],
  },
  notFound: {
    code: "404",
    title: "This page does not exist.",
    body: "The link may have changed or the page may have been removed.",
    back: "Back to home",
  },
};

import { en } from "./en";
import { es, type Dictionary } from "./es";

export type Lang = "es" | "en";

const dictionaries: Record<Lang, Dictionary> = { es, en };

export function getDictionary(lang: Lang): Dictionary {
  return dictionaries[lang];
}

export function otherLang(lang: Lang): Lang {
  return lang === "es" ? "en" : "es";
}

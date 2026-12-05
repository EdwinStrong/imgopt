export interface JobSession {
  jobId: string;
  accessToken: string;
}

export function parseJobSession(raw: string | null): JobSession | null {
  if (!raw) return null;
  try {
    const value = JSON.parse(raw) as Partial<JobSession> | null;
    if (
      !value ||
      typeof value.jobId !== "string" ||
      !value.jobId ||
      typeof value.accessToken !== "string" ||
      !value.accessToken
    ) {
      return null;
    }
    return { jobId: value.jobId, accessToken: value.accessToken };
  } catch {
    return null;
  }
}

export function readJobSession(key: string): JobSession | null {
  try {
    return parseJobSession(sessionStorage.getItem(key));
  } catch {
    return null;
  }
}

export function hasStoredJobSession(key: string): boolean {
  try {
    return sessionStorage.getItem(key) !== null;
  } catch {
    return false;
  }
}

export function storeJobSession(key: string, session: JobSession): void {
  try {
    sessionStorage.setItem(key, JSON.stringify(session));
  } catch {
    // Private mode can reject storage; polling still works in memory.
  }
}

export function clearJobSession(key: string): void {
  try {
    sessionStorage.removeItem(key);
  } catch {
    // Ignore storage failures.
  }
}

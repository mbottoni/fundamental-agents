import type { AxiosError } from 'axios';

interface ValidationError {
  loc: (string | number)[];
  msg: string;
  type: string;
}

/**
 * Whether the server refused the sign-in itself.
 *
 * Anything else (a deploy's 502, a 429, no connection) says nothing about it,
 * and must not sign the user out.
 */
export function isSignInRefused(err: unknown): boolean {
  const status = (err as AxiosError)?.response?.status;
  return status === 401 || status === 403;
}

/**
 * Extract a human-readable error message from an Axios error.
 *
 * Handles both:
 * - FastAPI HTTPException: { detail: "some string" }
 * - Pydantic validation: { detail: [{ msg: "...", loc: [...] }, ...] }
 */
export function getErrorMessage(err: unknown, fallback = 'An unexpected error occurred.'): string {
  const axiosError = err as AxiosError<{ detail: string | ValidationError[] }>;
  const detail = axiosError?.response?.data?.detail;

  if (!detail) return fallback;

  // HTTPException returns a plain string
  if (typeof detail === 'string') return detail;

  // Pydantic validation returns an array of error objects
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((e) => e.msg).join(' ');
  }

  return fallback;
}

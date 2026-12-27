/** Relative on the live site (one hostname); absolute in development and tests. */
export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';

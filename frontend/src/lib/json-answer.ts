/** The JSON of a reply, or an error with the server's own words. */
export async function jsonAnswer<T>(response: Response): Promise<T> {
  if (response.ok) return response.json();
  const body = await response.json().catch(() => ({}));
  throw new Error(
    typeof body.detail === 'string' ? body.detail : 'That did not work. Please try again.',
  );
}

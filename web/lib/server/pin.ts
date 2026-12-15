// The PIN that opens the online copy (JOBRADAR_PIN, set in Vercel). After the
// right PIN the browser keeps a cookie for 30 days. The cookie holds a hash of
// the PIN mixed with the Supabase secret key, never the PIN itself, so it
// cannot be made up from the PIN alone, and changing the PIN signs everyone out.
export const PIN_COOKIE = "jr_unlock";
export const PIN_DAYS = 30;

export const pinSet = () => (process.env.JOBRADAR_PIN || "").trim();

export async function pinToken(pin: string): Promise<string> {
  const salt = process.env.SUPABASE_SECRET_KEY || process.env.SUPABASE_SERVICE_ROLE_KEY || "";
  const bytes = new TextEncoder().encode(`jobradar-pin:${pin}:${salt}`);
  const hash = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, "0")).join("");
}

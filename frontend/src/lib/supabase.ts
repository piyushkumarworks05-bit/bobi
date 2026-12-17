import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { SUPABASE_KEY, SUPABASE_URL } from "@/config";

let client: SupabaseClient | undefined;
export function getClient() {
  return client ??= createClient(SUPABASE_URL, SUPABASE_KEY);
}

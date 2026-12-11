import { Container, getContainer } from "@cloudflare/containers";

interface Env {
  API: DurableObjectNamespace<Api>;
  // Secrets: `npx wrangler secret put <NAME>`
  SUPABASE_URL?: string;
  SUPABASE_SERVICE_ROLE_KEY?: string;
  INTERNAL_API_KEY?: string;
  OPENAI_API_KEY?: string;
  OPENAI_MODEL?: string;
}

const FORWARDED = [
  "SUPABASE_URL",
  "SUPABASE_SERVICE_ROLE_KEY",
  "INTERNAL_API_KEY",
  "OPENAI_API_KEY",
  "OPENAI_MODEL",
] as const;

export class Api extends Container<Env> {
  defaultPort = 8080;
  sleepAfter = "10m";
  enableInternet = true;

  constructor(ctx: DurableObjectState<{}>, env: Env) {
    super(ctx, env);
    const vars: Record<string, string> = { PORT: "8080" };
    for (const key of FORWARDED) {
      const value = env[key];
      if (value) vars[key] = value;
    }
    this.envVars = vars;
  }
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    // Single named instance serves all traffic.
    return getContainer(env.API, "main").fetch(request);
  },
};

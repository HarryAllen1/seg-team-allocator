import { DurableObject } from "cloudflare:workers";

interface Env {
  DJANGO_CONTAINER: DurableObjectNamespace;
  DATABASE_URL: string;
  DJANGO_ALLOWED_HOSTS: string;
  DJANGO_CSRF_TRUSTED_ORIGINS: string;
  DJANGO_SECRET_KEY: string;
}

const PORT = 8000;
const INACTIVITY_TIMEOUT_MS = 5 * 60 * 1000;

export class DjangoContainer extends DurableObject<Env> {
  private starting: Promise<void> | undefined;

  async fetch(request: Request): Promise<Response> {
    this.starting ??= this.startAndWaitForPort().finally(() => {
      this.starting = undefined;
    });
    await this.starting;

    const requestUrl = new URL(request.url);
    const containerUrl = new URL(request.url);
    containerUrl.protocol = "http:";
    containerUrl.host = "container";
    const forwarded = new Request(containerUrl, request);
    forwarded.headers.delete("host");
    forwarded.headers.set("x-forwarded-host", requestUrl.host);
    forwarded.headers.set("x-forwarded-proto", requestUrl.protocol.slice(0, -1));

    const container = this.ctx.container;
    if (!container) {
      throw new Error("No Django container is configured for this Durable Object");
    }

    return container.getTcpPort(PORT).fetch(forwarded);
  }

  private async startAndWaitForPort(): Promise<void> {
    const container = this.ctx.container;
    if (!container) {
      throw new Error("No Django container is configured for this Durable Object");
    }

    if (!container.running) {
      container.start({
        image: container.images.base,
        instance: "lite",
        enableInternet: true,
        env: {
          DATABASE_URL: this.env.DATABASE_URL,
          DJANGO_ALLOWED_HOSTS: this.env.DJANGO_ALLOWED_HOSTS,
          DJANGO_CSRF_TRUSTED_ORIGINS: this.env.DJANGO_CSRF_TRUSTED_ORIGINS,
          DJANGO_DEBUG: "False",
          DJANGO_SECRET_KEY: this.env.DJANGO_SECRET_KEY,
        },
      });
    }

    await container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS);

    const port = container.getTcpPort(PORT);
    for (let attempt = 0; attempt < 100; attempt++) {
      try {
        const response = await port.fetch("http://container/", {
          headers: { "x-forwarded-proto": "https" },
          signal: AbortSignal.timeout(1000),
        });
        await response.body?.cancel();
        if (response.ok) return;
      } catch {
        // The server may not be listening until Django finishes starting.
      }
      await scheduler.wait(200);
    }

    throw new Error(`Django container did not become ready on port ${PORT}`);
  }
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    return env.DJANGO_CONTAINER.getByName("django-app").fetch(request);
  },
};

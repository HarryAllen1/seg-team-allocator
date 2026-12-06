import { bindings, defineConfig, defineContainer, exports } from "cf/config";
import * as entrypoint from "./src/index.ts" with { type: "cf-worker" };

const django = defineContainer({
  name: "seg-team-allocator",
  schedulingPolicy: "durable-object",
  images: {
    base: {
      dockerfile: "./Dockerfile",
    },
  },
});

export default defineConfig({
  worker: {
    name: "seg-team-allocator",
    entrypoint,
    compatibilityDate: "2026-12-06",
    env: {
      DJANGO_CONTAINER: bindings.durableObject({
        worker: "seg-team-allocator",
        exportName: "DjangoContainer",
      }),
      DATABASE_URL: bindings.secret(),
      DJANGO_ALLOWED_HOSTS: bindings.secret(),
      DJANGO_CSRF_TRUSTED_ORIGINS: bindings.secret(),
      DJANGO_SECRET_KEY: bindings.secret(),
    },
    exports: {
      DjangoContainer: exports.durableObject({
        storage: "sqlite",
        container: django,
      }),
    },
  },
  containers: [django],
});

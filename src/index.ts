import { Hono } from "hono";
import { ApiContainer } from "./container";

export { ApiContainer };

const SINGLETON_NAME = "pranicka-api";

const app = new Hono<{ Bindings: Env }>();

app.all("*", (c) =>
  c.env.API_CONTAINER.getByName(SINGLETON_NAME).fetch(c.req.raw),
);

app.onError((error, c) => {
  console.error("API container route failed:", error);
  return c.json(
    {
      error: "container_unavailable",
      message:
        "API container is starting or unavailable. Retry in a minute on first deploy.",
    },
    502,
  );
});

export default app;
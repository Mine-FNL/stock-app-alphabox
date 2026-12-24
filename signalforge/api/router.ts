import { authRouter } from "./auth-router";
import { createRouter, publicQuery } from "./middleware";
import { communityRouter, feedRouter, workspaceRouter } from "./workspace-router";

export const appRouter = createRouter({
  ping: publicQuery.query(() => ({ ok: true, ts: Date.now() })),
  auth: authRouter,
  workspace: workspaceRouter,
  community: communityRouter,
  feed: feedRouter,
});

export type AppRouter = typeof appRouter;

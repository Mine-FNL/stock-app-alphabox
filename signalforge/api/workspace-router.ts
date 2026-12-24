import { z } from "zod";
import { authedQuery, createRouter, publicQuery } from "./middleware";
import {
  addWatchlistSymbol,
  createAlertRule,
  deleteAlertRule,
  getWorkspace,
  listCommunityMessages,
  postCommunityMessage,
  removeWatchlistSymbol,
  saveBacktest,
  setAlertRuleEnabled,
  setLessonCompleted,
  updateWorkspaceSettings,
} from "./queries/workspace";

const symbolSchema = z.string().trim().toUpperCase().regex(/^[A-Z][A-Z.\-]{0,9}$/, "Enter a valid ticker");
const settingsSchema = z.record(z.string(), z.unknown());
const jsonSchema = z.record(z.string(), z.unknown());

export const workspaceRouter = createRouter({
  get: authedQuery.query(({ ctx }) => getWorkspace(ctx.user.id)),
  addWatch: authedQuery.input(z.object({ symbol: symbolSchema })).mutation(({ ctx, input }) =>
    addWatchlistSymbol(ctx.user.id, input.symbol),
  ),
  removeWatch: authedQuery.input(z.object({ symbol: symbolSchema })).mutation(({ ctx, input }) =>
    removeWatchlistSymbol(ctx.user.id, input.symbol),
  ),
  createRule: authedQuery.input(z.object({
    name: z.string().trim().min(3).max(120),
    market: z.enum(["stocks", "options"]),
    config: jsonSchema,
  })).mutation(({ ctx, input }) => createAlertRule(ctx.user.id, input.name, input.market, input.config)),
  toggleRule: authedQuery.input(z.object({ id: z.number().int().positive(), enabled: z.boolean() })).mutation(({ ctx, input }) =>
    setAlertRuleEnabled(ctx.user.id, input.id, input.enabled),
  ),
  deleteRule: authedQuery.input(z.object({ id: z.number().int().positive() })).mutation(({ ctx, input }) =>
    deleteAlertRule(ctx.user.id, input.id),
  ),
  updateSettings: authedQuery.input(z.object({ settings: settingsSchema })).mutation(({ ctx, input }) =>
    updateWorkspaceSettings(ctx.user.id, input.settings),
  ),
  setLesson: authedQuery.input(z.object({ lessonId: z.string().min(1).max(80), completed: z.boolean() })).mutation(({ ctx, input }) =>
    setLessonCompleted(ctx.user.id, input.lessonId, input.completed),
  ),
  saveBacktest: authedQuery.input(z.object({
    name: z.string().trim().min(3).max(120),
    config: jsonSchema,
    result: jsonSchema,
  })).mutation(({ ctx, input }) => saveBacktest(ctx.user.id, input.name, input.config, input.result)),
});

export const communityRouter = createRouter({
  list: publicQuery.input(z.object({ channel: z.string().trim().min(1).max(40) })).query(({ input }) =>
    listCommunityMessages(input.channel),
  ),
  post: authedQuery.input(z.object({
    channel: z.string().trim().min(1).max(40),
    body: z.string().trim().min(1).max(1000),
    symbol: symbolSchema.optional(),
  })).mutation(({ ctx, input }) => postCommunityMessage(ctx.user.id, input.channel, input.body, input.symbol)),
});

export const feedRouter = createRouter({
  status: publicQuery.query(() => ({
    mode: process.env.MASSIVE_API_KEY ? "adapter-ready" : "simulation",
    provider: process.env.MASSIVE_API_KEY ? "Massive" : "SignalForge deterministic tape",
    liveEntitled: false,
    message: process.env.MASSIVE_API_KEY
      ? "A Massive credential is present. Exchange entitlement and streaming worker setup are still required before enabling live mode."
      : "Simulation engine active. No exchange feed is connected.",
  })),
});

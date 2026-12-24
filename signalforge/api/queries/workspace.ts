import { and, desc, eq } from "drizzle-orm";
import {
  alertRules,
  communityMessages,
  lessonProgress,
  savedBacktests,
  users,
  watchlistItems,
  workspaceSettings,
} from "@db/schema";
import { getDb } from "./connection";

export async function getWorkspace(userId: number) {
  const db = getDb();
  const [watchlist, rules, settings, lessons, backtests] = await Promise.all([
    db.select().from(watchlistItems).where(eq(watchlistItems.userId, userId)).orderBy(desc(watchlistItems.createdAt)),
    db.select().from(alertRules).where(eq(alertRules.userId, userId)).orderBy(desc(alertRules.createdAt)),
    db.select().from(workspaceSettings).where(eq(workspaceSettings.userId, userId)).limit(1),
    db.select().from(lessonProgress).where(eq(lessonProgress.userId, userId)),
    db.select().from(savedBacktests).where(eq(savedBacktests.userId, userId)).orderBy(desc(savedBacktests.createdAt)).limit(20),
  ]);
  return { watchlist, rules, settings: settings[0]?.settings ?? null, lessons, backtests };
}

export async function addWatchlistSymbol(userId: number, symbol: string) {
  await getDb().insert(watchlistItems).values({ userId, symbol }).onDuplicateKeyUpdate({ set: { symbol } });
  return { symbol };
}

export async function removeWatchlistSymbol(userId: number, symbol: string) {
  await getDb().delete(watchlistItems).where(and(eq(watchlistItems.userId, userId), eq(watchlistItems.symbol, symbol)));
  return { symbol };
}

export async function createAlertRule(userId: number, name: string, market: "stocks" | "options", config: unknown) {
  const [{ id }] = await getDb().insert(alertRules).values({ userId, name, market, config: config as Record<string, unknown> }).$returningId();
  return getDb().query.alertRules.findFirst({ where: eq(alertRules.id, id) });
}

export async function setAlertRuleEnabled(userId: number, id: number, enabled: boolean) {
  await getDb().update(alertRules).set({ enabled }).where(and(eq(alertRules.id, id), eq(alertRules.userId, userId)));
  return { id, enabled };
}

export async function deleteAlertRule(userId: number, id: number) {
  await getDb().delete(alertRules).where(and(eq(alertRules.id, id), eq(alertRules.userId, userId)));
  return { id };
}

export async function updateWorkspaceSettings(userId: number, settings: Record<string, unknown>) {
  await getDb().insert(workspaceSettings).values({ userId, settings }).onDuplicateKeyUpdate({ set: { settings } });
  return settings;
}

export async function setLessonCompleted(userId: number, lessonId: string, completed: boolean) {
  const db = getDb();
  if (completed) {
    await db.insert(lessonProgress).values({ userId, lessonId }).onDuplicateKeyUpdate({ set: { lessonId } });
  } else {
    await db.delete(lessonProgress).where(and(eq(lessonProgress.userId, userId), eq(lessonProgress.lessonId, lessonId)));
  }
  return { lessonId, completed };
}

export async function saveBacktest(userId: number, name: string, config: unknown, result: unknown) {
  const [{ id }] = await getDb().insert(savedBacktests).values({
    userId,
    name,
    config: config as Record<string, unknown>,
    result: result as Record<string, unknown>,
  }).$returningId();
  return getDb().query.savedBacktests.findFirst({ where: eq(savedBacktests.id, id) });
}

export async function listCommunityMessages(channel: string) {
  return getDb()
    .select({
      id: communityMessages.id,
      channel: communityMessages.channel,
      symbol: communityMessages.symbol,
      body: communityMessages.body,
      createdAt: communityMessages.createdAt,
      author: users.name,
      avatar: users.avatar,
    })
    .from(communityMessages)
    .innerJoin(users, eq(communityMessages.userId, users.id))
    .where(eq(communityMessages.channel, channel))
    .orderBy(desc(communityMessages.createdAt))
    .limit(100);
}

export async function postCommunityMessage(userId: number, channel: string, body: string, symbol?: string) {
  const [{ id }] = await getDb().insert(communityMessages).values({ userId, channel, body, symbol }).$returningId();
  const [message] = await getDb()
    .select({
      id: communityMessages.id,
      channel: communityMessages.channel,
      symbol: communityMessages.symbol,
      body: communityMessages.body,
      createdAt: communityMessages.createdAt,
      author: users.name,
      avatar: users.avatar,
    })
    .from(communityMessages)
    .innerJoin(users, eq(communityMessages.userId, users.id))
    .where(eq(communityMessages.id, id));
  return message;
}

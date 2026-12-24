import {
  mysqlTable,
  mysqlEnum,
  serial,
  varchar,
  text,
  timestamp,
  bigint,
  json,
  boolean,
  uniqueIndex,
  index,
} from "drizzle-orm/mysql-core";

export const users = mysqlTable("users", {
  id: serial("id").primaryKey(),
  unionId: varchar("unionId", { length: 255 }).notNull().unique(),
  name: varchar("name", { length: 255 }),
  email: varchar("email", { length: 320 }),
  avatar: text("avatar"),
  role: mysqlEnum("role", ["user", "admin"]).default("user").notNull(),
  createdAt: timestamp("createdAt").defaultNow().notNull(),
  updatedAt: timestamp("updatedAt").defaultNow().notNull().$onUpdate(() => new Date()),
  lastSignInAt: timestamp("lastSignInAt").defaultNow().notNull(),
});

export const watchlistItems = mysqlTable(
  "watchlist_items",
  {
    id: serial("id").primaryKey(),
    userId: bigint("userId", { mode: "number", unsigned: true }).notNull(),
    symbol: varchar("symbol", { length: 20 }).notNull(),
    createdAt: timestamp("createdAt").defaultNow().notNull(),
  },
  (table) => [uniqueIndex("watchlist_user_symbol").on(table.userId, table.symbol)],
);

export const alertRules = mysqlTable(
  "alert_rules",
  {
    id: serial("id").primaryKey(),
    userId: bigint("userId", { mode: "number", unsigned: true }).notNull(),
    name: varchar("name", { length: 120 }).notNull(),
    market: mysqlEnum("market", ["stocks", "options"]).notNull(),
    config: json("config").notNull(),
    enabled: boolean("enabled").default(true).notNull(),
    createdAt: timestamp("createdAt").defaultNow().notNull(),
    updatedAt: timestamp("updatedAt").defaultNow().notNull().$onUpdate(() => new Date()),
  },
  (table) => [index("alert_rules_user").on(table.userId)],
);

export const workspaceSettings = mysqlTable("workspace_settings", {
  id: serial("id").primaryKey(),
  userId: bigint("userId", { mode: "number", unsigned: true }).notNull().unique(),
  settings: json("settings").notNull(),
  updatedAt: timestamp("updatedAt").defaultNow().notNull().$onUpdate(() => new Date()),
});

export const communityMessages = mysqlTable(
  "community_messages",
  {
    id: serial("id").primaryKey(),
    userId: bigint("userId", { mode: "number", unsigned: true }).notNull(),
    channel: varchar("channel", { length: 40 }).default("floor").notNull(),
    symbol: varchar("symbol", { length: 20 }),
    body: text("body").notNull(),
    createdAt: timestamp("createdAt").defaultNow().notNull(),
  },
  (table) => [index("community_channel_created").on(table.channel, table.createdAt)],
);

export const lessonProgress = mysqlTable(
  "lesson_progress",
  {
    id: serial("id").primaryKey(),
    userId: bigint("userId", { mode: "number", unsigned: true }).notNull(),
    lessonId: varchar("lessonId", { length: 80 }).notNull(),
    completedAt: timestamp("completedAt").defaultNow().notNull(),
  },
  (table) => [uniqueIndex("lesson_user_lesson").on(table.userId, table.lessonId)],
);

export const savedBacktests = mysqlTable(
  "saved_backtests",
  {
    id: serial("id").primaryKey(),
    userId: bigint("userId", { mode: "number", unsigned: true }).notNull(),
    name: varchar("name", { length: 120 }).notNull(),
    config: json("config").notNull(),
    result: json("result").notNull(),
    createdAt: timestamp("createdAt").defaultNow().notNull(),
  },
  (table) => [index("backtests_user_created").on(table.userId, table.createdAt)],
);

export type User = typeof users.$inferSelect;
export type InsertUser = typeof users.$inferInsert;
export type WatchlistItem = typeof watchlistItems.$inferSelect;
export type AlertRule = typeof alertRules.$inferSelect;
export type CommunityMessage = typeof communityMessages.$inferSelect;
export type SavedBacktest = typeof savedBacktests.$inferSelect;

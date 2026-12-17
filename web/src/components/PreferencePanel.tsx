import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { FEEDBACK_SIGNAL_LABELS, feedbackSignalLabel, formatDateTime } from "../lib/share";
import type { FeedbackSignal, Plan, PreferenceProfile, Recipe } from "../types";

const SIGNALS: FeedbackSignal[] = ["like", "dislike", "too_troublesome"];
const VISIBLE_EVENT_LIMIT = 12;

interface Props {
  householdId: string;
  recipes: Recipe[];
  plan: Plan | null;
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "操作失败，请稍后重试";
}

const feedbackKey = (householdId: string) => ["feedback", householdId] as const;
const profileKey = (householdId: string) => ["preference-profile", householdId] as const;

export default function PreferencePanel({ householdId, recipes, plan }: Props) {
  const queryClient = useQueryClient();
  const mountedRef = useRef(true);
  const householdIdRef = useRef(householdId);
  householdIdRef.current = householdId;
  const pendingRecipesRef = useRef<Set<string>>(new Set());
  const deletePendingRef = useRef<string | null>(null);
  const clearPendingRef = useRef(false);

  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingRecipeIds, setPendingRecipeIds] = useState<Set<string>>(() => new Set());
  const [pendingDeleteId, setPendingDeleteId] = useState<string | null>(null);
  const [clearConfirm, setClearConfirm] = useState(false);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    pendingRecipesRef.current = new Set();
    deletePendingRef.current = null;
    clearPendingRef.current = false;
    setNotice(null);
    setActionError(null);
    setPendingRecipeIds(new Set());
    setPendingDeleteId(null);
    setClearConfirm(false);
  }, [householdId]);

  const eventsQuery = useQuery({
    queryKey: feedbackKey(householdId),
    queryFn: () => api.feedback(householdId),
  });
  const profileQuery = useQuery({
    queryKey: profileKey(householdId),
    queryFn: () => api.preferenceProfile(householdId),
  });

  const recipeNames = useMemo(
    () => new Map(recipes.map((recipe) => [recipe.id, recipe.name])),
    [recipes],
  );
  const recipeName = (recipeId: string) => recipeNames.get(recipeId) ?? recipeId;

  const planRecipes = useMemo(() => {
    if (!plan) return [];
    const ids: string[] = [];
    const seen = new Set<string>();
    for (const day of plan.days) {
      for (const item of day.items) {
        if (!seen.has(item.recipe_id)) {
          seen.add(item.recipe_id);
          ids.push(item.recipe_id);
        }
      }
    }
    return ids.map((id) => ({ id, name: recipeNames.get(id) ?? id }));
  }, [plan, recipeNames]);

  const events = eventsQuery.data ?? [];
  const latestByRecipe = useMemo(() => {
    const latest = new Map<string, FeedbackSignal>();
    for (const event of events) {
      if (!latest.has(event.recipe_id)) latest.set(event.recipe_id, event.signal);
    }
    return latest;
  }, [events]);

  const addFeedback = useMutation({
    mutationFn: (variables: {
      householdId: string;
      recipeId: string;
      recipeName: string;
      signal: FeedbackSignal;
    }) => api.addFeedback(variables.householdId, variables.recipeId, variables.signal),
    onSuccess: (data, variables) => {
      queryClient.setQueryData<PreferenceProfile>(
        profileKey(variables.householdId),
        data.profile,
      );
      void queryClient.invalidateQueries({ queryKey: feedbackKey(variables.householdId) });
      if (!mountedRef.current || householdIdRef.current !== variables.householdId) return;
      pendingRecipesRef.current.delete(variables.recipeId);
      setPendingRecipeIds(new Set(pendingRecipesRef.current));
      setNotice(
        `已记录「${variables.recipeName}」：${feedbackSignalLabel(variables.signal)}，将作为下次生成计划的软偏好。`,
      );
      setActionError(null);
    },
    onError: (error, variables) => {
      if (!mountedRef.current || householdIdRef.current !== variables.householdId) return;
      pendingRecipesRef.current.delete(variables.recipeId);
      setPendingRecipeIds(new Set(pendingRecipesRef.current));
      setNotice(null);
      setActionError(errorMessage(error));
    },
  });

  const deleteFeedback = useMutation({
    mutationFn: (variables: {
      householdId: string;
      eventId: string;
      recipeName: string;
    }) => api.deleteFeedback(variables.householdId, variables.eventId),
    onSuccess: (profile, variables) => {
      queryClient.setQueryData<PreferenceProfile>(
        profileKey(variables.householdId),
        profile,
      );
      void queryClient.invalidateQueries({ queryKey: feedbackKey(variables.householdId) });
      if (!mountedRef.current || householdIdRef.current !== variables.householdId) return;
      deletePendingRef.current = null;
      setPendingDeleteId(null);
      setNotice(`已删除对「${variables.recipeName}」的一条反馈，偏好档案已重算。`);
      setActionError(null);
    },
    onError: (error, variables) => {
      if (!mountedRef.current || householdIdRef.current !== variables.householdId) return;
      deletePendingRef.current = null;
      setPendingDeleteId(null);
      setNotice(null);
      setActionError(errorMessage(error));
    },
  });

  const clearProfile = useMutation({
    mutationFn: (targetHouseholdId: string) => api.clearPreferenceProfile(targetHouseholdId),
    onSuccess: (profile, targetHouseholdId) => {
      queryClient.setQueryData<PreferenceProfile>(profileKey(targetHouseholdId), profile);
      void queryClient.invalidateQueries({ queryKey: feedbackKey(targetHouseholdId) });
      void queryClient.invalidateQueries({ queryKey: profileKey(targetHouseholdId) });
      if (!mountedRef.current || householdIdRef.current !== targetHouseholdId) return;
      clearPendingRef.current = false;
      setClearConfirm(false);
      setNotice("偏好档案已清空，后续计划不再使用这些反馈。");
      setActionError(null);
    },
    onError: (error, targetHouseholdId) => {
      if (!mountedRef.current || householdIdRef.current !== targetHouseholdId) return;
      clearPendingRef.current = false;
      setNotice(null);
      setActionError(errorMessage(error));
    },
  });

  const submitFeedback = (recipeId: string, name: string, signal: FeedbackSignal) => {
    if (
      pendingRecipesRef.current.size > 0 ||
      deletePendingRef.current !== null ||
      clearPendingRef.current
    ) {
      return;
    }
    pendingRecipesRef.current.add(recipeId);
    setPendingRecipeIds(new Set(pendingRecipesRef.current));
    setActionError(null);
    const targetHouseholdId = householdId;
    addFeedback.mutate(
      { householdId: targetHouseholdId, recipeId, recipeName: name, signal },
      {
        onSettled: () => {
          if (householdIdRef.current !== targetHouseholdId) return;
          pendingRecipesRef.current.delete(recipeId);
          if (mountedRef.current) setPendingRecipeIds(new Set(pendingRecipesRef.current));
        },
      },
    );
  };

  const removeEvent = (eventId: string, name: string) => {
    if (
      pendingRecipesRef.current.size > 0 ||
      deletePendingRef.current !== null ||
      clearPendingRef.current
    ) {
      return;
    }
    deletePendingRef.current = eventId;
    setPendingDeleteId(eventId);
    setActionError(null);
    const targetHouseholdId = householdId;
    deleteFeedback.mutate(
      { householdId: targetHouseholdId, eventId, recipeName: name },
      {
        onSettled: () => {
          if (householdIdRef.current !== targetHouseholdId) return;
          deletePendingRef.current = null;
          if (mountedRef.current) setPendingDeleteId(null);
        },
      },
    );
  };

  const confirmClear = () => {
    if (
      pendingRecipesRef.current.size > 0 ||
      deletePendingRef.current !== null ||
      clearPendingRef.current
    ) {
      return;
    }
    clearPendingRef.current = true;
    setActionError(null);
    const targetHouseholdId = householdId;
    clearProfile.mutate(targetHouseholdId, {
      onSettled: () => {
        if (householdIdRef.current !== targetHouseholdId) return;
        clearPendingRef.current = false;
      },
    });
  };

  const queryError = eventsQuery.error
    ? errorMessage(eventsQuery.error)
    : profileQuery.error
      ? errorMessage(profileQuery.error)
      : null;
  const profile = profileQuery.data;
  const clearing = clearProfile.isPending;
  const mutationBusy =
    clearing || pendingDeleteId !== null || pendingRecipeIds.size > 0;
  const busyLabel = clearing
    ? "正在清空偏好档案…"
    : pendingDeleteId !== null
      ? "正在删除反馈…"
      : pendingRecipeIds.size > 0
        ? "正在保存反馈…"
        : null;

  return (
    <section
      className="panel family-tool-panel"
      aria-labelledby="feedback-panel-title"
      aria-busy={mutationBusy}
    >
      <div className="family-tool-head">
        <div>
          <h2 id="feedback-panel-title">口味反馈与偏好</h2>
          <p className="workspace-subtitle">
            只记录你对本周菜品的显式反馈；作为下次生成计划的软偏好，不放宽过敏原、预算、库存与营养硬约束。
          </p>
        </div>
        <span className="chip">显式反馈 · 可删除</span>
      </div>

      <div className="family-tool-body">
        {queryError ? (
          <div className="inline-error family-tool-error" role="alert">
            <span>反馈数据加载失败：{queryError}</span>
            <button
              type="button"
              className="ghost-button"
              onClick={() => {
                void eventsQuery.refetch();
                void profileQuery.refetch();
              }}
            >
              重试
            </button>
          </div>
        ) : null}

        {profile ? (
          <div className="chip-row feedback-summary" aria-label="偏好档案摘要">
            {SIGNALS.map((signal) => (
              <span className="chip" key={signal}>
                {FEEDBACK_SIGNAL_LABELS[signal]} {profile.signal_counts[signal] ?? 0}
              </span>
            ))}
            <span className="chip">档案修订 {profile.revision}</span>
            <span className="chip">共 {profile.total_events} 条反馈</span>
          </div>
        ) : null}

        {!plan ? (
          <p className="family-tool-empty">生成一周计划后，可在这里对本周菜品逐道反馈。</p>
        ) : planRecipes.length === 0 ? (
          <p className="family-tool-empty">当前计划没有可反馈的菜品。</p>
        ) : (
          <div className="feedback-recipe-list">
            {planRecipes.map((recipe) => {
              const latest = latestByRecipe.get(recipe.id);
              return (
                <div className="feedback-recipe" key={recipe.id}>
                  <strong>{recipe.name}</strong>
                  <div
                    className="feedback-choices"
                    role="group"
                    aria-label={`对${recipe.name}反馈`}
                  >
                    {SIGNALS.map((signal) => (
                      <button
                        type="button"
                        key={signal}
                        className={`ghost-button feedback-choice ${
                          latest === signal ? "active" : ""
                        }`}
                        aria-pressed={latest === signal}
                        disabled={mutationBusy}
                        onClick={() => submitFeedback(recipe.id, recipe.name, signal)}
                      >
                        {FEEDBACK_SIGNAL_LABELS[signal]}
                      </button>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {busyLabel ? (
          <p className="family-tool-empty" role="status">
            {busyLabel}
          </p>
        ) : null}
        {notice ? (
          <p className="success-box family-tool-notice" role="status">
            {notice}
          </p>
        ) : null}
        {actionError ? (
          <p className="inline-error family-tool-error" role="alert">
            {actionError}
          </p>
        ) : null}

        <div className="feedback-history">
          <div className="feedback-history-head">
            <h3>最近反馈</h3>
            {profile && profile.total_events > 0 ? (
              clearConfirm ? (
                <div className="feedback-clear-confirm" role="group" aria-label="确认清空偏好档案">
                  <span>确认清空全部反馈？</span>
                  <button
                    type="button"
                    className="ghost-button danger-choice"
                    disabled={mutationBusy}
                    onClick={confirmClear}
                  >
                    {clearing ? "清空中…" : "确认清空"}
                  </button>
                  <button
                    type="button"
                    className="ghost-button"
                    disabled={mutationBusy}
                    onClick={() => setClearConfirm(false)}
                  >
                    取消
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  className="ghost-button"
                  disabled={mutationBusy}
                  onClick={() => setClearConfirm(true)}
                >
                  清空偏好档案
                </button>
              )
            ) : null}
          </div>

          {eventsQuery.isLoading ? (
            <p className="family-tool-empty">载入反馈记录…</p>
          ) : events.length === 0 ? (
            <p className="family-tool-empty">尚未记录反馈。</p>
          ) : (
            <>
              <ul className="feedback-event-list">
                {events.slice(0, VISIBLE_EVENT_LIMIT).map((event) => {
                  const name = recipeName(event.recipe_id);
                  const deleting = pendingDeleteId === event.id;
                  return (
                    <li className="feedback-event" key={event.id}>
                      <div>
                        <strong>{name}</strong>
                        <small>
                          {feedbackSignalLabel(event.signal)} ·{" "}
                          {formatDateTime(event.created_at)}
                        </small>
                      </div>
                      <button
                        type="button"
                        className="ghost-button"
                        aria-label={`删除对${name}的反馈`}
                        disabled={mutationBusy}
                        onClick={() => removeEvent(event.id, name)}
                      >
                        {deleting ? "删除中…" : "删除"}
                      </button>
                    </li>
                  );
                })}
              </ul>
              {events.length > VISIBLE_EVENT_LIMIT ? (
                <p className="family-tool-empty">
                  仅显示最近 {VISIBLE_EVENT_LIMIT} 条，共 {events.length} 条记录。
                </p>
              ) : null}
            </>
          )}
        </div>
      </div>
    </section>
  );
}
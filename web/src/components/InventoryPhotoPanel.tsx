import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { api } from "../api";
import type {
  ConfirmInventoryItem,
  InventoryPhotoDraft,
  InventoryPhotoUpload,
} from "../types";

const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
type ImageMime = InventoryPhotoUpload["mime_type"];
type ResolveAction = "confirm" | "discard";

interface SelectedImage {
  householdId: string;
  filename: string;
  mimeType: ImageMime;
  imageBase64: string;
  previewUrl: string;
  size: number;
}

interface DraftOverride {
  householdId: string;
  draft: InventoryPhotoDraft;
}

interface ScopedMessage {
  householdId: string;
  message: string;
}

interface ScopedNotice {
  householdId: string;
  text: string;
}

interface DraftFormState {
  draftId: string;
  included: Record<string, boolean>;
  grams: Record<string, string>;
  expires: Record<string, string>;
  ack: Record<string, boolean>;
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "操作失败，请稍后重试";
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function normalizeMime(file: File): ImageMime | null {
  if (file.type) {
    if (file.type === "image/jpeg" || file.type === "image/jpg") return "image/jpeg";
    if (file.type === "image/png") return "image/png";
    if (file.type === "image/webp") return "image/webp";
    return null;
  }
  const lower = file.name.toLowerCase();
  if (lower.endsWith(".jpg") || lower.endsWith(".jpeg")) return "image/jpeg";
  if (lower.endsWith(".png")) return "image/png";
  if (lower.endsWith(".webp")) return "image/webp";
  return null;
}

function buildInitialForm(draft: InventoryPhotoDraft): DraftFormState {
  const included: Record<string, boolean> = {};
  const grams: Record<string, string> = {};
  const expires: Record<string, string> = {};
  const ack: Record<string, boolean> = {};
  for (const item of draft.items) {
    included[item.food_id] = true;
    grams[item.food_id] = String(item.grams);
    expires[item.food_id] = "7";
    ack[item.food_id] = false;
  }
  return { draftId: draft.id, included, grams, expires, ack };
}

const photosKey = (householdId: string) => ["inventory-photos", householdId] as const;

export default function InventoryPhotoPanel({ householdId }: { householdId: string }) {
  const queryClient = useQueryClient();
  const householdIdRef = useRef(householdId);
  householdIdRef.current = householdId;

  const [selectedImage, setSelectedImage] = useState<SelectedImage | null>(null);
  const [override, setOverride] = useState<DraftOverride | null>(null);
  const [notice, setNotice] = useState<ScopedNotice | null>(null);
  const [actionError, setActionError] = useState<ScopedMessage | null>(null);
  const [formError, setFormError] = useState<ScopedMessage | null>(null);
  const [draftForm, setDraftForm] = useState<DraftFormState | null>(null);
  const [uploadingHouseholds, setUploadingHouseholds] = useState<Set<string>>(
    () => new Set(),
  );
  const uploadingRef = useRef<Set<string>>(new Set());
  const [resolvingActions, setResolvingActions] = useState<Map<string, ResolveAction>>(
    () => new Map(),
  );
  const resolvingRef = useRef<Map<string, ResolveAction>>(new Map());
  const fileReadTokenRef = useRef(0);

  useEffect(() => {
    fileReadTokenRef.current += 1;
    setSelectedImage(null);
    setOverride(null);
    setNotice(null);
    setActionError(null);
    setFormError(null);
    setDraftForm(null);
  }, [householdId]);

  useEffect(
    () => () => {
      fileReadTokenRef.current += 1;
    },
    [],
  );

  const photos = useQuery({
    queryKey: photosKey(householdId),
    queryFn: () => api.inventoryPhotos(householdId),
  });

  const beginUploading = (ownerId: string) => {
    uploadingRef.current.add(ownerId);
    setUploadingHouseholds(new Set(uploadingRef.current));
  };

  const endUploading = (ownerId: string) => {
    uploadingRef.current.delete(ownerId);
    setUploadingHouseholds(new Set(uploadingRef.current));
  };

  const beginResolving = (draftId: string, action: ResolveAction) => {
    resolvingRef.current.set(draftId, action);
    setResolvingActions(new Map(resolvingRef.current));
  };

  const endResolving = (draftId: string) => {
    resolvingRef.current.delete(draftId);
    setResolvingActions(new Map(resolvingRef.current));
  };

  const analyzeMutation = useMutation({
    mutationFn: (variables: { householdId: string; payload: InventoryPhotoUpload }) =>
      api.analyzeInventoryPhoto(variables.householdId, variables.payload),
    onSuccess: (draft, variables) => {
      queryClient.setQueryData<InventoryPhotoDraft[]>(
        photosKey(variables.householdId),
        (existing = []) => [draft, ...existing.filter((item) => item.id !== draft.id)],
      );
      void queryClient.invalidateQueries({ queryKey: photosKey(variables.householdId) });
      if (householdIdRef.current !== variables.householdId) return;
      setOverride({ householdId: variables.householdId, draft });
      setDraftForm(null);
      setSelectedImage(null);
      setFormError(null);
      setActionError(null);
      setNotice(null);
    },
    onError: (error, variables) => {
      if (householdIdRef.current !== variables.householdId) return;
      setFormError({
        householdId: variables.householdId,
        message: `识别失败：${errorMessage(error)}`,
      });
    },
    onSettled: (_data, _error, variables) => {
      endUploading(variables.householdId);
    },
  });

  const confirmMutation = useMutation({
    mutationFn: (variables: {
      householdId: string;
      draftId: string;
      items: ConfirmInventoryItem[];
    }) =>
      api.confirmInventoryPhoto(variables.householdId, variables.draftId, {
        items: variables.items,
      }),
    onSuccess: (result, variables) => {
      queryClient.setQueryData<InventoryPhotoDraft[]>(
        photosKey(variables.householdId),
        (existing) =>
          existing
            ? existing.map((item) => (item.id === result.draft.id ? result.draft : item))
            : [result.draft],
      );
      void queryClient.invalidateQueries({ queryKey: photosKey(variables.householdId) });
      void queryClient.invalidateQueries({ queryKey: ["household", variables.householdId] });
      void queryClient.invalidateQueries({ queryKey: ["households"] });
      if (householdIdRef.current !== variables.householdId) return;
      setOverride({ householdId: variables.householdId, draft: result.draft });
      setDraftForm(null);
      setActionError(null);
      setNotice({
        householdId: variables.householdId,
        text: `已确认入库 ${result.added_lots.length} 项食材，库存已更新。`,
      });
    },
    onError: (error, variables) => {
      if (householdIdRef.current !== variables.householdId) return;
      setActionError({ householdId: variables.householdId, message: errorMessage(error) });
    },
    onSettled: (_data, _error, variables) => {
      endResolving(variables.draftId);
    },
  });

  const discardMutation = useMutation({
    mutationFn: (variables: { householdId: string; draftId: string }) =>
      api.discardInventoryPhoto(variables.householdId, variables.draftId),
    onSuccess: (draft, variables) => {
      queryClient.setQueryData<InventoryPhotoDraft[]>(
        photosKey(variables.householdId),
        (existing) =>
          existing
            ? existing.map((item) => (item.id === draft.id ? draft : item))
            : [draft],
      );
      void queryClient.invalidateQueries({ queryKey: photosKey(variables.householdId) });
      if (householdIdRef.current !== variables.householdId) return;
      setOverride({ householdId: variables.householdId, draft });
      setDraftForm(null);
      setActionError(null);
      setNotice({
        householdId: variables.householdId,
        text: "已放弃本次识别草稿，未写入库存。",
      });
    },
    onError: (error, variables) => {
      if (householdIdRef.current !== variables.householdId) return;
      setActionError({ householdId: variables.householdId, message: errorMessage(error) });
    },
    onSettled: (_data, _error, variables) => {
      endResolving(variables.draftId);
    },
  });

  const visibleImage = selectedImage?.householdId === householdId ? selectedImage : null;
  const visibleOverride = override?.householdId === householdId ? override.draft : null;
  const visibleNotice = notice?.householdId === householdId ? notice.text : null;
  const visibleActionError =
    actionError?.householdId === householdId ? actionError.message : null;
  const visibleFormError = formError?.householdId === householdId ? formError.message : null;
  const drafts = photos.data ?? [];
  const pendingDrafts = drafts.filter(
    (draft) =>
      draft.status === "awaiting_confirmation" && draft.id !== visibleOverride?.id,
  );
  const currentDraft =
    visibleOverride?.status === "awaiting_confirmation"
      ? visibleOverride
      : (pendingDrafts[0] ?? null);
  const activeForm =
    currentDraft === null
      ? null
      : draftForm?.draftId === currentDraft.id
        ? draftForm
        : buildInitialForm(currentDraft);
  const uploadBusy = uploadingHouseholds.has(householdId);
  const resolvingKind = currentDraft
    ? (resolvingActions.get(currentDraft.id) ?? null)
    : null;
  const resolvingCurrent = resolvingKind !== null;
  const includedItems = currentDraft
    ? currentDraft.items.filter((item) => activeForm?.included[item.food_id] ?? true)
    : [];
  const unackedItems = includedItems.filter(
    (item) => item.requires_confirmation && !(activeForm?.ack[item.food_id] ?? false),
  );

  const updateDraftForm = (updater: (base: DraftFormState) => DraftFormState) => {
    if (!currentDraft || !activeForm) return;
    setDraftForm(updater(activeForm));
  };

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    const owner = householdId;
    const token = ++fileReadTokenRef.current;
    event.target.value = "";
    if (!file) {
      setSelectedImage(null);
      return;
    }
    setFormError(null);
    setActionError(null);
    setNotice(null);
    const mime = normalizeMime(file);
    if (!mime) {
      setSelectedImage(null);
      setFormError({
        householdId: owner,
        message: "仅支持 JPG、PNG 或 WebP 图片，请重新选择。",
      });
      return;
    }
    if (file.size === 0) {
      setSelectedImage(null);
      setFormError({ householdId: owner, message: "图片文件为空，请重新选择。" });
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setSelectedImage(null);
      setFormError({
        householdId: owner,
        message: "图片不能超过 5MB，请压缩后再上传。",
      });
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (token !== fileReadTokenRef.current || householdIdRef.current !== owner) return;
      const result = typeof reader.result === "string" ? reader.result : "";
      const comma = result.indexOf(",");
      const imageBase64 = comma >= 0 ? result.slice(comma + 1) : "";
      if (!imageBase64) {
        setSelectedImage(null);
        setFormError({
          householdId: owner,
          message: "读取图片失败，请重新选择。",
        });
        return;
      }
      setSelectedImage({
        householdId: owner,
        filename: file.name || "inventory-photo",
        mimeType: mime,
        imageBase64,
        previewUrl: result,
        size: file.size,
      });
    };
    reader.onerror = () => {
      if (token !== fileReadTokenRef.current || householdIdRef.current !== owner) return;
      setSelectedImage(null);
      setFormError({ householdId: owner, message: "读取图片失败，请重新选择。" });
    };
    reader.readAsDataURL(file);
  };

  const handleAnalyze = () => {
    const owner = householdId;
    if (uploadingRef.current.has(owner)) return;
    if (!visibleImage) return;
    beginUploading(owner);
    setFormError(null);
    setActionError(null);
    setNotice(null);
    analyzeMutation.mutate({
      householdId: owner,
      payload: {
        filename: visibleImage.filename,
        mime_type: visibleImage.mimeType,
        image_base64: visibleImage.imageBase64,
      },
    });
  };

  const handleConfirm = () => {
    if (!currentDraft || !activeForm || resolvingRef.current.has(currentDraft.id)) return;
    const owner = currentDraft.household_id;
    const items = currentDraft.items.filter(
      (item) => activeForm.included[item.food_id] ?? true,
    );
    if (items.length === 0) {
      setActionError({ householdId: owner, message: "请至少选择一项食材后再确认入库。" });
      return;
    }
    const payloadItems: ConfirmInventoryItem[] = [];
    const missingAck: string[] = [];
    for (const item of items) {
      const gramsText = (activeForm.grams[item.food_id] ?? "").trim();
      const grams = Number(gramsText);
      if (!gramsText || !Number.isFinite(grams) || grams <= 0 || grams > 5000) {
        setActionError({
          householdId: owner,
          message: `${item.name} 的克重需大于 0 且不超过 5000 克。`,
        });
        return;
      }
      const expiryText = (activeForm.expires[item.food_id] ?? "").trim();
      const expires = Number(expiryText);
      if (
        !expiryText ||
        !Number.isInteger(expires) ||
        expires < 0 ||
        expires > 365
      ) {
        setActionError({
          householdId: owner,
          message: `${item.name} 的保质期需为 0–365 天的整数。`,
        });
        return;
      }
      if (item.requires_confirmation && !activeForm.ack[item.food_id]) {
        missingAck.push(item.name);
      }
      payloadItems.push({
        food_id: item.food_id,
        grams,
        expires_in_days: expires,
        acknowledge_low_confidence: item.requires_confirmation
          ? Boolean(activeForm.ack[item.food_id])
          : false,
      });
    }
    if (missingAck.length > 0) {
      setActionError({
        householdId: owner,
        message: `低置信度食材需逐项勾选确认：${missingAck.join("、")}`,
      });
      return;
    }
    beginResolving(currentDraft.id, "confirm");
    setActionError(null);
    setNotice(null);
    confirmMutation.mutate({
      householdId: owner,
      draftId: currentDraft.id,
      items: payloadItems,
    });
  };

  const handleDiscard = () => {
    if (!currentDraft || resolvingRef.current.has(currentDraft.id)) return;
    const owner = currentDraft.household_id;
    beginResolving(currentDraft.id, "discard");
    setActionError(null);
    setNotice(null);
    discardMutation.mutate({ householdId: owner, draftId: currentDraft.id });
  };

  return (
    <section className="panel inventory-photo-panel" aria-labelledby="inventory-photo-heading">
      <div className="workspace-header inventory-photo-header">
        <div>
          <h2 id="inventory-photo-heading">库存拍照</h2>
          <p className="workspace-title inventory-photo-title">先确认，再入库</p>
          <p className="workspace-subtitle">
            照片只生成识别草稿；低置信度食材必须逐项确认，未确认草稿不会修改库存或进入计划。
          </p>
        </div>
      </div>
      <div className="inventory-photo-body">
        {visibleNotice ? (
          <p className="action-notice" role="status">
            {visibleNotice}
          </p>
        ) : null}
        {photos.isError ? (
          <div className="inline-error inventory-inline-error" role="alert">
            读取识别草稿失败：{errorMessage(photos.error)}。仍可上传新照片。
          </div>
        ) : null}

        {currentDraft ? (
          <div className="inventory-draft">
            <div className="inventory-draft-head">
              <div>
                <strong>待确认草稿</strong>
                <span className="field-hint">
                  {" "}
                  · {currentDraft.items.length} 项候选 · 识别耗时 {currentDraft.latency_ms} ms
                  · {currentDraft.model}
                </span>
              </div>
              <span className="chip warn">待确认入库</span>
            </div>
            <p className="field-hint">
              图片 {currentDraft.image_mime} · {formatBytes(currentDraft.image_bytes)} ·
              置信度阈值 {Math.round(currentDraft.confidence_threshold * 100)}%。
              只有下方勾选并确认的食材会写入库存。
            </p>
            {currentDraft.unknown_food_ids.length > 0 ? (
              <p className="inventory-empty inventory-unknown-warning" role="note">
                已忽略 {currentDraft.unknown_food_ids.length} 项食材库外食材：
                {currentDraft.unknown_food_ids.join("、")}。如需纳入库存，请重新拍照或手动添加。
              </p>
            ) : null}

            {currentDraft.items.length === 0 ? (
              <p className="inventory-empty">
                未识别到候选食材。可以放弃此草稿，或重新拍照。
              </p>
            ) : (
              <ul className="inventory-item-list" aria-label="识别食材列表">
                {currentDraft.items.map((item) => {
                  const included = activeForm?.included[item.food_id] ?? true;
                  const acked = activeForm?.ack[item.food_id] ?? false;
                  return (
                    <li
                      key={item.food_id}
                      className={`inventory-item ${item.requires_confirmation ? "low-confidence" : ""}`}
                    >
                      <label className="inventory-item-check">
                        <input
                          type="checkbox"
                          aria-label={`纳入 ${item.name}`}
                          checked={included}
                          disabled={resolvingCurrent}
                          onChange={(event) =>
                            updateDraftForm((form) => ({
                              ...form,
                              included: {
                                ...form.included,
                                [item.food_id]: event.target.checked,
                              },
                            }))
                          }
                        />
                        <span>
                          <strong>{item.name}</strong>
                          <small>{item.food_id}</small>
                        </span>
                      </label>
                      <div className="inventory-item-fields">
                        <label className="canteen-field">
                          <span className="field-label">克重</span>
                          <input
                            className="text-input inventory-number-input"
                            type="number"
                            min={1}
                            max={5000}
                            step={1}
                            aria-label={`${item.name} 克重`}
                            value={activeForm?.grams[item.food_id] ?? ""}
                            disabled={!included || resolvingCurrent}
                            onChange={(event) =>
                              updateDraftForm((form) => ({
                                ...form,
                                grams: {
                                  ...form.grams,
                                  [item.food_id]: event.target.value,
                                },
                              }))
                            }
                          />
                        </label>
                        <label className="canteen-field">
                          <span className="field-label">保质期（天）</span>
                          <input
                            className="text-input inventory-number-input"
                            type="number"
                            min={0}
                            max={365}
                            step={1}
                            aria-label={`${item.name} 保质期（天）`}
                            value={activeForm?.expires[item.food_id] ?? ""}
                            disabled={!included || resolvingCurrent}
                            onChange={(event) =>
                              updateDraftForm((form) => ({
                                ...form,
                                expires: {
                                  ...form.expires,
                                  [item.food_id]: event.target.value,
                                },
                              }))
                            }
                          />
                        </label>
                      </div>
                      <div className="inventory-confidence">
                        <span className={`chip ${item.requires_confirmation ? "warn" : ""}`}>
                          置信度 {Math.round(item.confidence * 100)}%
                        </span>
                        {item.requires_confirmation ? (
                          <label className="inventory-ack">
                            <input
                              type="checkbox"
                              aria-label={`确认低置信度 ${item.name}`}
                              checked={acked}
                              disabled={!included || resolvingCurrent}
                              onChange={(event) =>
                                updateDraftForm((form) => ({
                                  ...form,
                                  ack: {
                                    ...form.ack,
                                    [item.food_id]: event.target.checked,
                                  },
                                }))
                              }
                            />
                            <span>低置信度，我已核对并确认采用</span>
                          </label>
                        ) : null}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}

            {currentDraft.items.length > 0 ? (
              <p className="field-hint">
                已选择 {includedItems.length} 项
                {unackedItems.length > 0
                  ? `；还有 ${unackedItems.length} 项低置信度未确认`
                  : "；确认后将追加到当前家庭库存"}
              </p>
            ) : null}
            {visibleActionError ? (
              <div className="inline-error inventory-inline-error" role="alert">
                {visibleActionError}
              </div>
            ) : null}
            <div className="inventory-actions">
              <button
                className="primary-button"
                onClick={handleConfirm}
                disabled={
                  resolvingCurrent ||
                  includedItems.length === 0 ||
                  unackedItems.length > 0 ||
                  currentDraft.items.length === 0
                }
              >
                {resolvingKind === "confirm" ? "入库中…" : "确认入库"}
              </button>
              <button
                className="ghost-button"
                onClick={handleDiscard}
                disabled={resolvingCurrent}
              >
                {resolvingKind === "discard" ? "放弃中…" : "放弃草稿"}
              </button>
            </div>
          </div>
        ) : photos.isLoading ? (
          <p className="workspace-subtitle">正在读取识别草稿…</p>
        ) : (
          <div className="inventory-upload">
            <div className="field-head">
              <label
                className="field-label"
                htmlFor={`inventory-photo-file-${householdId}`}
              >
                库存照片
              </label>
              <span className="field-hint">JPG / PNG / WebP · 不超过 5MB</span>
            </div>
            <input
              key={householdId}
              id={`inventory-photo-file-${householdId}`}
              className="text-input inventory-file-input"
              type="file"
              accept="image/jpeg,image/png,image/webp"
              capture="environment"
              onChange={handleFileChange}
              disabled={uploadBusy}
            />
            {visibleImage ? (
              <div className="inventory-preview">
                <img src={visibleImage.previewUrl} alt="库存照片预览" />
                <div>
                  <strong>{visibleImage.filename}</strong>
                  <p className="field-hint">
                    {visibleImage.mimeType} · {formatBytes(visibleImage.size)} ·
                    原图不会保存，仅记录哈希用于审计
                  </p>
                </div>
              </div>
            ) : (
              <p className="field-hint">
                尚未选择照片。识别结果只是草稿，不会直接修改库存或进入计划。
              </p>
            )}
            {visibleFormError ? (
              <div className="inline-error inventory-inline-error" role="alert">
                {visibleFormError}
              </div>
            ) : null}
            <div className="inventory-actions">
              <button
                className="primary-button"
                onClick={handleAnalyze}
                disabled={uploadBusy || !visibleImage}
              >
                {uploadBusy
                  ? "识别中…"
                  : visibleFormError && visibleImage
                    ? "重试识别"
                    : "识别食材"}
              </button>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
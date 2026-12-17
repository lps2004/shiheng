import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "./api";
import AiRail from "./components/AiRail";
import CanteenReportPage from "./components/CanteenReportPage";
import GroceryPanel from "./components/GroceryPanel";
import HouseholdSidebar from "./components/HouseholdSidebar";
import IntakePage from "./components/IntakePage";
import InventoryPhotoPanel from "./components/InventoryPhotoPanel";
import PlanBoard from "./components/PlanBoard";
import PreferencePanel from "./components/PreferencePanel";
import RagAskPage from "./components/RagAskPage";
import ShareExportPanel from "./components/ShareExportPanel";
import SharedPlanPage from "./components/SharedPlanPage";
import SummaryStats from "./components/SummaryStats";
import TopBar, { type AppView } from "./components/TopBar";
import { sharedTokenFromPath } from "./lib/share";

export default function App() {
  const sharedToken = sharedTokenFromPath(window.location.pathname);
  return sharedToken ? <SharedPlanPage token={sharedToken} /> : <FamilyApp />;
}

function FamilyApp() {
  const queryClient = useQueryClient();
  const [view, setView] = useState<AppView>("family");
  const [householdId, setHouseholdId] = useState("h1");
  const [planId, setPlanId] = useState<string | null>(null);

  const households = useQuery({ queryKey: ["households"], queryFn: api.households });
  const household = useQuery({
    queryKey: ["household", householdId],
    queryFn: () => api.household(householdId),
  });
  const recipes = useQuery({ queryKey: ["recipes"], queryFn: api.recipes });
  const history = useQuery({
    queryKey: ["history", householdId],
    queryFn: () => api.history(householdId),
  });
  const plan = useQuery({
    queryKey: ["plan", planId],
    queryFn: () => api.plan(planId!),
    enabled: Boolean(planId),
  });

  const generate = useMutation({
    mutationFn: () => api.generate(householdId),
    onSuccess: (data) => {
      setPlanId(data.plan.id);
      void queryClient.invalidateQueries({ queryKey: ["history", householdId] });
    },
  });

  const selectHousehold = (id: string) => {
    setHouseholdId(id);
    setPlanId(null);
  };

  const selectPlan = (id: string) => {
    setPlanId(id);
  };

  const handleImproved = (newPlanId: string) => {
    setPlanId(newPlanId);
    void queryClient.invalidateQueries({ queryKey: ["history", householdId] });
  };

  const handleUseHousehold = (id: string) => {
    setHouseholdId(id);
    setPlanId(null);
    setView("family");
    window.scrollTo(0, 0);
    void queryClient.invalidateQueries({ queryKey: ["households"] });
  };

  const changeView = (next: AppView) => {
    setView(next);
    window.scrollTo(0, 0);
  };

  const currentPlan = plan.data?.plan ?? null;
  const error =
    generate.error?.message ??
    plan.error?.message ??
    households.error?.message ??
    household.error?.message;

  return (
    <div className="app-shell">
      <TopBar view={view} onViewChange={changeView} />
      {view === "canteen" ? (
        <CanteenReportPage />
      ) : view === "rag" ? (
        <RagAskPage />
      ) : view === "intake" ? (
        <IntakePage
          households={households.data ?? []}
          defaultHouseholdId={householdId}
          onUseHousehold={handleUseHousehold}
        />
      ) : (
      <main className="layout">
        <HouseholdSidebar
          households={households.data ?? []}
          selectedId={householdId}
          household={household.data}
          history={history.data ?? []}
          activePlanId={planId}
          generating={generate.isPending}
          onSelectHousehold={selectHousehold}
          onSelectPlan={selectPlan}
          onGenerate={() => generate.mutate()}
        />

        <section className="workspace">
          <div className="panel">
            <div className="workspace-header">
              <div>
                <h2>当前计划</h2>
                <p className="workspace-title">
                  {household.data?.name ?? "载入家庭"} · 七天 × 三餐
                </p>
                <p className="workspace-subtitle">
                  主菜 / 配菜 / 主食 · 预算、库存、过敏原与营养窗口均为硬约束；成本为采购增量，库存抵扣不计入
                </p>
              </div>
              <div className="chip-row" style={{ marginTop: 0 }}>
                <span className="chip">
                  {currentPlan ? (currentPlan.status === "optimal" ? "最优解" : "可行解") : "待生成"}
                </span>
                <span className="chip">
                  {currentPlan ? `v${currentPlan.version}` : "—"}
                </span>
                {currentPlan ? <span className="chip">已通过 Verifier</span> : null}
              </div>
            </div>

            {error ? <div className="inline-error">{error}</div> : null}

            {!currentPlan ? (
              <div className="empty-state">
                <h3>先把“能不能吃”算清楚</h3>
                <p>
                  选择左侧家庭，生成本周计划。系统会先过滤过敏原与厨具，再用 CP-SAT
                  求预算、库存、营养和份量，最后让独立校验器复算，未通过不会返回。
                </p>
                <button
                  className="primary-button"
                  onClick={() => generate.mutate()}
                  disabled={generate.isPending}
                >
                  {generate.isPending ? "求解中…" : "生成本周计划"}
                </button>
              </div>
            ) : (
              <>
                <SummaryStats plan={currentPlan} />
                <PlanBoard plan={currentPlan} recipes={recipes.data ?? []} />
              </>
            )}
          </div>

          {currentPlan ? (
            <div className="workspace">
              <GroceryPanel grocery={currentPlan.grocery} />
            </div>
          ) : null}

          {currentPlan ? (
            <ShareExportPanel
              key={`share-${currentPlan.id}`}
              planId={currentPlan.id}
              householdId={householdId}
            />
          ) : null}

          <PreferencePanel
            key={`feedback-${householdId}`}
            householdId={householdId}
            recipes={recipes.data ?? []}
            plan={currentPlan}
          />

          <InventoryPhotoPanel householdId={householdId} />
        </section>

        <AiRail planId={currentPlan?.id ?? null} onImproved={handleImproved} />
      </main>
      )}
    </div>
  );
}
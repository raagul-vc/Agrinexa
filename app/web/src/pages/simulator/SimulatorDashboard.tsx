import { Database, FlaskConical } from "lucide-react";
import { useDeepLinkBlock, useEstate } from "../../state";
import Solutions from "./Solutions";
import { DataBadge, Empty, PageHead, Spinner } from "../../ui";

// Module 3 - Block Solutions. The what-if simulator UI is parked for now; its
// backend (/api/feature3/context, /simulate, /scenarios) stays intact.
export default function SimulatorDashboard() {
  const { estate, estateId, estates } = useEstate();
  const linkBlock = useDeepLinkBlock();

  if (!estateId) {
    if (!estates.length) return <Empty title="No estate selected" icon={<Database size={22} />}>Add an estate in settings to see block solutions.</Empty>;
    return <Spinner label="Loading estate" />;
  }

  return (
    <div className="grid" style={{ gap: 18 }}>
      <PageHead
        eyebrow={<><FlaskConical size={14} />Module 3 · Block Solutions</>}
        title={<span style={{ display: "inline-flex", alignItems: "center", gap: 10 }}>{estate?.name ?? "Estate"} {estate && <DataBadge c={estate.data_class} />}</span>}
      />
      <Solutions estateId={estateId} focusBlock={linkBlock} />
    </div>
  );
}

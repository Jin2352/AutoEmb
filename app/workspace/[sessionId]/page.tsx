import WorkspaceClient from "@/components/autoemb/workspace-client";

export default async function WorkspacePage({
  params,
}: {
  params: Promise<{ sessionId: string }>;
}) {
  const { sessionId } = await params;
  return <WorkspaceClient sessionId={sessionId} />;
}


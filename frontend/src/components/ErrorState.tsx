import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { ApiError } from "@/api/client";

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const api = error instanceof ApiError ? error : null;
  const text = api
    ? `${api.message}${api.requestId ? ` · request ${api.requestId}` : ""}`
    : "Could not reach the API.";
  return (
    <EmptyState
      bare
      title="Something went wrong"
      text={text}
      action={
        onRetry ? (
          <Button variant="secondary" size="sm" onClick={onRetry}>
            Retry
          </Button>
        ) : undefined
      }
    />
  );
}

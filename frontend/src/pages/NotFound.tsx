import { Link } from "react-router";
import { EmptyState } from "@/components/ui/empty-state";

export function NotFound() {
  return (
    <EmptyState
      tall
      title="Page not found"
      text="That page does not exist."
      action={
        <Link to="/" className="text-sm text-accent-2 hover:underline">
          Back to overview
        </Link>
      }
    />
  );
}

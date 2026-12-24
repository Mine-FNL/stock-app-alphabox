import { Link } from "react-router";
import { EmptyState } from "@/components/terminal/primitives";

export default function NotFound() {
  return (
    <EmptyState
      title="Page not found"
      description="This address does not match a page in the terminal."
      action={<Link className="text-xs text-market-blue hover:underline" to="/">Go to the overview</Link>}
    />
  );
}

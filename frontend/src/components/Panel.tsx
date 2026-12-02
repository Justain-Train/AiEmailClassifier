import type { ReactNode } from "react";
import { Card, CardContent, CardHeader } from "@/components/ui/card";

/** A titled card: affectUI Card with our spacing. */
export function Panel({
  title,
  description,
  action,
  children,
  className = "",
  bodyClassName = "",
  testId,
}: {
  title?: ReactNode;
  description?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
  testId?: string;
}) {
  return (
    <Card className={`enter flat ${className}`} data-testid={testId}>
      {title !== undefined && (
        <CardHeader title={title} description={description} action={action} />
      )}
      <CardContent className={bodyClassName}>{children}</CardContent>
    </Card>
  );
}

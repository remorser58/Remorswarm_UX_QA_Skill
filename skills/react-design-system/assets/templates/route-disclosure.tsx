import { Collapsible } from "@base-ui/react/collapsible";
import type { ReactNode } from "react";

type RouteDisclosureProps = {
  label: string;
  children: ReactNode;
};

export function RouteDisclosure({ label, children }: RouteDisclosureProps) {
  return (
    <Collapsible.Root className="border-y border-border-default text-text-primary">
      <Collapsible.Trigger className="block min-h-11 w-full py-2 text-start font-medium [overflow-wrap:anywhere]">
        {label}
      </Collapsible.Trigger>
      <Collapsible.Panel className="motion-collapse">
        <div className="pb-4 text-text-secondary [overflow-wrap:anywhere]">{children}</div>
      </Collapsible.Panel>
    </Collapsible.Root>
  );
}

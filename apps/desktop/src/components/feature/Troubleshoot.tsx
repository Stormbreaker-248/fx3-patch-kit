// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// "Something not working?": the common problems (lib/troubleshoot.ts), each with the one thing to do, and a way to
// report it. Shown on Start (at the end), on the Camera screen, and from the command palette.

import { LifeBuoy, MessageSquareText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/navigation";
import { loaderOffer, useCatalogue } from "@/lib/catalogue";
import { troubleCases } from "@/lib/troubleshoot";
import { cn } from "@/lib/utils";
import { useApp } from "@/store/app";
import { openFeedback } from "@/store/report";
import { bodyById } from "@/lib/bodies";

export function Troubleshoot({ className }: { className?: string }) {
  const { bodyId, firmware } = useApp();
  const cat = useCatalogue();
  const body = bodyById(bodyId);
  const cases = troubleCases(body, firmware, loaderOffer(cat, body.model, firmware) !== "none");
  return (
    <section aria-labelledby="troubleshoot" className={cn("rounded-xl border bg-card/50 px-4 py-3", className)}>
      <h2 id="troubleshoot" className="flex items-center gap-2 text-[14.5px] font-semibold tracking-[-0.01em]">
        <LifeBuoy className="size-4 text-primary" /> Something not working?
      </h2>
      <Accordion type="single" collapsible className="mt-1">
        {cases.map((c) => (
          <AccordionItem key={c.id} value={c.id}>
            <AccordionTrigger>{c.title}</AccordionTrigger>
            <AccordionContent>
              <p className="text-[13px] leading-relaxed text-foreground/85">{c.text}</p>
            </AccordionContent>
          </AccordionItem>
        ))}
      </Accordion>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-[12.5px] text-muted-foreground">
        <span>Still stuck?</span>
        <Button size="sm" variant="outline" onClick={() => openFeedback("problem")}>
          <MessageSquareText /> Report a problem
        </Button>
      </div>
    </section>
  );
}

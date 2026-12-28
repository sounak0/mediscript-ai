import type { ComponentProps } from "react"
import { Slot } from "@radix-ui/react-slot"
import { cn } from "@/utils/cn"

const buttonClasses = "inline-flex items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-medium shadow-xs hover:bg-slate-50 focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-60 cursor-pointer"

export function Button({ className, asChild, ...props }: ComponentProps<"button"> & { asChild?: boolean }) {
  const Comp = asChild ? Slot : "button"
  return <Comp className={cn(buttonClasses, className)} {...props} />
}

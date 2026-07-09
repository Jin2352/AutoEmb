"use client"

import * as React from "react"
import { Slot } from "@radix-ui/react-slot"

import { Button, type ButtonProps } from "@/components/ui/button"

type Button1Props = Omit<ButtonProps, "variant"> & {
  variant?: ButtonProps["variant"] | "inverse"
  mode?: "icon" | string
  arrow?: boolean
}

const Button1 = React.forwardRef<HTMLButtonElement, Button1Props>(
  ({ mode, size, variant, ...props }, ref) => (
    <Button
      ref={ref}
      size={mode === "icon" ? "icon" : size}
      variant={variant === "inverse" ? "ghost" : variant}
      {...props}
    />
  ),
)
Button1.displayName = "Button"

export { Button1 as Button, Slot }


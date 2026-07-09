"use client"

import * as React from "react"

import { Button } from "@/components/ui/button"

interface CalendarProps {
  mode?: "single"
  selected?: Date
  onSelect?: (date: Date | undefined) => void
}

function Calendar({ selected, onSelect }: CalendarProps) {
  const today = new Date()
  const days = Array.from({ length: 14 }, (_, index) => {
    const day = new Date(today)
    day.setDate(today.getDate() - index)
    return day
  })

  return (
    <div className="grid w-64 grid-cols-2 gap-2 p-3">
      {days.map((day) => (
        <Button
          key={day.toDateString()}
          variant={selected?.toDateString() === day.toDateString() ? "default" : "ghost"}
          size="sm"
          onClick={() => onSelect?.(day)}
        >
          {day.toLocaleDateString()}
        </Button>
      ))}
    </div>
  )
}

export { Calendar }


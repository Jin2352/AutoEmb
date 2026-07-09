"use client"

import * as React from "react"
import { useMemo, useState } from "react"
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { Checkbox } from "@/components/ui/checkbox"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
} from "@/components/ui/dropdown-menu"
import { Calendar } from "@/components/ui/calendar"
import { Popover, PopoverTrigger, PopoverContent } from "@/components/ui/popover"
import { MoreVertical } from "lucide-react"

export interface FlexiColumn<T> {
  key: keyof T | string
  header: string
  render?: (row: T) => React.ReactNode
  className?: string
}

interface FlexiFilterTableProps<T> {
  data: T[]
  columns: FlexiColumn<T>[]
  searchKeys?: (keyof T | string)[]
  emptyText?: string
  className?: string
}

export default function FlexiFilterTable<T extends Record<string, unknown>>({
  data,
  columns,
  searchKeys,
  emptyText = "No rows",
  className,
}: FlexiFilterTableProps<T>) {
  const [selectedRows, setSelectedRows] = useState<Set<number>>(new Set())
  const [search, setSearch] = useState("")
  const [status, setStatus] = useState("All")
  const [joinedAfter, setJoinedAfter] = useState<Date | undefined>()

  const statusValues = useMemo(() => {
    const values = new Set<string>()
    data.forEach((row) => {
      const value = row.status ?? row.ok ?? row.kind
      if (value) values.add(String(value))
    })
    return ["All", ...Array.from(values)]
  }, [data])

  const filteredData = useMemo(() => {
    return data.filter((item) => {
      const keys = searchKeys?.length ? searchKeys : columns.map((column) => column.key)
      if (status !== "All") {
        const value = item.status ?? item.ok ?? item.kind
        if (String(value) !== status) return false
      }
      if (
        search &&
        !keys.some((key) => String(item[key] ?? "").toLowerCase().includes(search.toLowerCase()))
      ) {
        return false
      }
      return true
    })
  }, [columns, data, search, searchKeys, status])

  const toggleRow = (id: number) => {
    setSelectedRows((prev) => {
      const newSet = new Set(prev)
      if (newSet.has(id)) {
        newSet.delete(id)
      } else {
        newSet.add(id)
      }
      return newSet
    })
  }

  return (
    <div className={`bg-background border rounded-lg overflow-hidden ${className ?? ""}`}>
      <div className="p-4 flex flex-col gap-3 md:flex-row md:flex-wrap items-start md:items-center">
        <Input
          placeholder="Search name or email"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="md:w-1/4"
        />

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="outline">{status}</Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent>
            {statusValues.map((s) => (
              <DropdownMenuItem key={s} onClick={() => setStatus(s)}>
                {s}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>

        <Popover>
          <PopoverTrigger asChild>
            <Button variant="outline">{joinedAfter ? joinedAfter.toDateString() : "Joined After"}</Button>
          </PopoverTrigger>
          <PopoverContent className="p-0">
            <Calendar mode="single" selected={joinedAfter} onSelect={setJoinedAfter} />
          </PopoverContent>
        </Popover>
      </div>

      <div className="max-h-[400px] overflow-y-auto">
        <Table>
          <TableHeader className="sticky top-0 bg-background z-10">
            <TableRow>
              <TableHead>
                <Checkbox
                  checked={selectedRows.size === data.length && data.length > 0}
                  onCheckedChange={(checked) =>
                    setSelectedRows(checked ? new Set(data.map((_, index) => index)) : new Set())
                  }
                />
              </TableHead>
              {columns.map((column) => (
                <TableHead key={String(column.key)} className={column.className}>
                  {column.header}
                </TableHead>
              ))}
              <TableHead>Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {filteredData.map((row, index) => (
              <TableRow key={index} className="hover:bg-muted/30">
                <TableCell>
                  <Checkbox checked={selectedRows.has(index)} onCheckedChange={() => toggleRow(index)} />
                </TableCell>
                {columns.map((column) => (
                  <TableCell key={String(column.key)} className={column.className}>
                    {column.render ? column.render(row) : String(row[column.key] ?? "")}
                  </TableCell>
                ))}
                <TableCell>
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <Button size="icon" variant="ghost">
                        <MoreVertical className="h-4 w-4" />
                      </Button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent>
                      <DropdownMenuItem>View</DropdownMenuItem>
                      <DropdownMenuItem>Edit</DropdownMenuItem>
                      <DropdownMenuItem className="text-red-600">Delete</DropdownMenuItem>
                    </DropdownMenuContent>
                  </DropdownMenu>
                </TableCell>
              </TableRow>
            ))}
            {filteredData.length === 0 && (
              <TableRow>
                <TableCell colSpan={columns.length + 2} className="py-8 text-center text-muted-foreground">
                  {emptyText}
                </TableCell>
              </TableRow>
            )}
          </TableBody>
          <TableFooter className="sticky bottom-0 bg-background">
            <TableRow>
              <TableCell colSpan={columns.length + 1}>Total Rows</TableCell>
              <TableCell>{filteredData.length}</TableCell>
            </TableRow>
          </TableFooter>
        </Table>
      </div>
    </div>
  )
}


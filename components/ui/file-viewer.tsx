"use client"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  ResizableHandle,
  ResizablePanel,
  ResizablePanelGroup,
} from "@/components/ui/resizable"
import { ScrollArea } from "@/components/ui/scroll-area"
import { cn } from "@/lib/utils"
import {
  Check,
  Copy,
  FileCode,
  FileIcon,
  FolderIcon,
  FolderOpenIcon,
  Save,
  X,
} from "lucide-react"
import { useMemo, useState, useRef, useEffect } from "react"

export interface ApiComponent {
  name: string
  version: string
  files: Array<{
    path: string
    content?: string
  }>
}

interface TreeViewElement {
  id: string
  name: string
  isSelectable?: boolean
  children?: TreeViewElement[]
}

function CodeEditor({
  code,
  lang = "txt",
  onChange,
  readOnly = false,
  className,
}: {
  code: string
  lang?: string
  onChange?: (value: string) => void
  readOnly?: boolean
  className?: string
}) {
  const lines = code.split("\n")
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  // Auto-resize height
  useEffect(() => {
    const ta = textareaRef.current
    if (ta) {
      ta.style.height = "auto"
      ta.style.height = ta.scrollHeight + "px"
    }
  }, [code])

  const handleInput = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    onChange?.(e.target.value)
    // Recalc height
    const ta = e.target
    ta.style.height = "auto"
    ta.style.height = ta.scrollHeight + "px"
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    // Tab 鈫?spaces
    if (e.key === "Tab") {
      e.preventDefault()
      const ta = e.currentTarget
      const start = ta.selectionStart
      const end = ta.selectionEnd
      const val = ta.value
      ta.value = val.substring(0, start) + "  " + val.substring(end)
      ta.selectionStart = ta.selectionEnd = start + 2
      onChange?.(ta.value)
    }
  }

  return (
    <>
      <style>{`
        .code-editor { border-radius: 0.5rem; overflow: hidden; border: 1px solid #e7e5e4; }
        .code-editor .editor-wrap { display: flex; background: #fafaf9; font-size: 0.875rem; line-height: 1.5; }
        .code-editor .line-numbers-rows { display: flex; flex-direction: column; padding: 1rem 0.2rem 1rem 0.2rem; margin-right: 0.2rem; border-right: 1px solid #e7e5e4; text-align: right; color: #a8a29e; font-size: 0.8755rem; user-select: none; flex-shrink: 0; }
        .code-editor .line-numbers-rows > span { display: block; min-width: 2rem; line-height: 1.5; }
        .code-editor textarea { flex: 1; padding: 1rem; border: none; outline: none; resize: none; background: transparent; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 0.875rem; line-height: 1.5; white-space: pre; overflow-wrap: normal; overflow-x: auto; color: #292524; }
        .code-editor textarea:focus { background: #fefefe; }
        .code-editor textarea[readonly] { cursor: default; color: #44403c; }
      `}</style>
      <div className={cn("code-editor", className)}>
        <div className="editor-wrap">
          <span className="line-numbers-rows">
            {lines.map((_, index) => (
              <span key={index}>{index + 1}</span>
            ))}
          </span>
          <textarea
            ref={textareaRef}
            value={code}
            onChange={handleInput}
            onKeyDown={handleKeyDown}
            readOnly={readOnly}
            spellCheck={false}
            data-lang={lang}
          />
        </div>
      </div>
    </>
  )
}

function buildTree(files: ApiComponent["files"]): TreeViewElement[] {
  const root: TreeViewElement[] = []
  for (const file of files) {
    const parts = file.path.split("/")
    let level = root
    parts.forEach((part, index) => {
      const id = parts.slice(0, index + 1).join("/")
      let node = level.find((item) => item.id === id)
      if (!node) {
        node = {
          id,
          name: part,
          isSelectable: index === parts.length - 1,
          children: index === parts.length - 1 ? undefined : [],
        }
        level.push(node)
      }
      if (node.children) level = node.children
    })
  }
  return root
}

function collectFolderIds(items: TreeViewElement[]): string[] {
  const ids: string[] = []
  for (const item of items) {
    if (item.children?.length) {
      ids.push(item.id, ...collectFolderIds(item.children))
    }
  }
  return ids
}

function FileTree({
  items,
  selected,
  onSelect,
  level = 0,
}: {
  items: TreeViewElement[]
  selected: string
  onSelect: (id: string) => void
  level?: number
}) {
  const defaultOpenFolders = useMemo(() => new Set(collectFolderIds(items)), [items])
  const [openFolders, setOpenFolders] = useState<Set<string>>(defaultOpenFolders)

  useEffect(() => {
    setOpenFolders(defaultOpenFolders)
  }, [defaultOpenFolders])

  return (
    <div>
      {items.map((item) => {
        const isFolder = Boolean(item.children?.length)
        const isOpen = openFolders.has(item.id)
        const Icon = isFolder ? (isOpen ? FolderOpenIcon : FolderIcon) : FileIcon
        return (
          <div key={item.id}>
            <button
              type="button"
              className={cn(
                "flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-stone-100 text-stone-600",
                selected === item.id && "bg-stone-200/80 text-stone-900 font-medium",
              )}
              style={{ paddingLeft: `${level * 0.85 + 0.5}rem` }}
              onClick={() => {
                if (isFolder) {
                  setOpenFolders((current) => {
                    const next = new Set(current)
                    if (next.has(item.id)) {
                      next.delete(item.id)
                    } else {
                      next.add(item.id)
                    }
                    return next
                  })
                } else {
                  onSelect(item.id)
                }
              }}
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span className="truncate">{item.name}</span>
            </button>
            {isFolder && isOpen && item.children && (
              <FileTree items={item.children} selected={selected} onSelect={onSelect} level={level + 1} />
            )}
          </div>
        )
      })}
    </div>
  )
}

function FileHeader({
  component,
  activePath,
  copied,
  dirty,
  saving,
  onCopy,
  onSave,
  onCancelEdit,
}: {
  component: ApiComponent
  activePath: string
  copied: boolean
  dirty?: boolean
  saving?: boolean
  onCopy: () => void
  onSave?: () => void
  onCancelEdit?: () => void
}) {
  const ext = activePath.split(".").pop()?.toUpperCase() ?? "TEXT"
  return (
    <div className="flex items-center justify-between border-b border-stone-200 p-4">
      <div className="flex min-w-0 items-center gap-3">
        <FileCode className="h-5 w-5 text-stone-400" />
        <div className="min-w-0">
          <div className="truncate text-sm font-medium text-stone-700">{activePath}</div>
          <div className="text-xs text-stone-500">
            {component.name}
            {component.version && <> {component.version}</>}
            {dirty && <span className="ml-2 text-amber-600 font-medium">鈼?Modified</span>}
          </div>
        </div>
      </div>
      <div className="flex items-center gap-2">
        <Badge variant="secondary" className="bg-stone-100 text-stone-600 border-stone-200">{ext}</Badge>
        {dirty && (
          <>
            <Button variant="outline" size="sm" onClick={onCancelEdit} title="Discard changes">
              <X className="h-3 w-3 mr-1" /> Cancel
            </Button>
            <Button size="sm" onClick={onSave} disabled={saving} className="bg-emerald-600 hover:bg-emerald-700 text-white">
              <Save className="h-3 w-3 mr-1" /> {saving ? "Saving..." : "Save"}
            </Button>
          </>
        )}
        {!dirty && (
          <Button variant="outline" size="sm" onClick={onCopy} title="Copy file content">
            {copied ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
            {copied ? "Copied" : "Copy"}
          </Button>
        )}
      </div>
    </div>
  )
}

interface FileViewerProps {
  component: ApiComponent
  className?: string
  /** Called when user saves edited file content. */
  onSaveFile?: (path: string, content: string) => Promise<void>
  breakpoints?: { file: string; line: number }[]
  onLineClick?: (file: string, line: number) => void
}

export default function ComponentFileViewer({ component, className, onSaveFile }: FileViewerProps) {
  const files = useMemo(() => component.files.filter((file) => file.content), [component.files])
  const tree = useMemo(() => buildTree(files), [files])
  const [selectedFile, setSelectedFile] = useState(files[0]?.path ?? "")
  const [copied, setCopied] = useState(false)
  const [editContent, setEditContent] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  const activeFile = files.find((file) => file.path === selectedFile) ?? files[0]
  const displayContent = editContent ?? activeFile?.content ?? ""
  const dirty = editContent !== null && editContent !== activeFile?.content

  // Reset edit state when switching files
  useEffect(() => {
    setEditContent(null)
  }, [selectedFile])

  useEffect(() => {
    if (files.length === 0) {
      setSelectedFile("")
      return
    }

    if (!files.some((file) => file.path === selectedFile)) {
      setSelectedFile(files[0].path)
    }
  }, [files, selectedFile])

  const handleCopy = async () => {
    if (!activeFile?.content) return
    await navigator.clipboard.writeText(displayContent)
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1200)
  }

  const handleSave = async () => {
    if (!activeFile || editContent === null || !onSaveFile) return
    setSaving(true)
    try {
      await onSaveFile(activeFile.path, editContent)
      // Update the file content in place
      activeFile.content = editContent
      setEditContent(null)
    } catch {
      // keep dirty state on failure
    }
    setSaving(false)
  }

  const handleCancelEdit = () => {
    setEditContent(null)
  }

  return (
    <div className={cn("h-full min-h-0 rounded-lg border bg-stone-50", className)}>
      <ResizablePanelGroup direction="horizontal" className="h-full min-h-0">
        <ResizablePanel defaultSize={28} minSize={18} maxSize={42}>
          <div className="flex h-full min-h-0 flex-col bg-white rounded-tl-lg rounded-bl-lg">
            <div className="shrink-0 border-b border-stone-200 p-4">
              <div className="text-sm font-semibold text-stone-800">{component.name}</div>
              {component.version && <div className="text-xs text-stone-500">{component.version}</div>}
            </div>
            <ScrollArea className="min-h-0 flex-1 p-3">
              <FileTree items={tree} selected={selectedFile} onSelect={setSelectedFile} />
            </ScrollArea>
          </div>
        </ResizablePanel>
        <ResizableHandle withHandle />
        <ResizablePanel defaultSize={72}>
          <div className="flex h-full min-h-0 flex-col bg-white rounded-tr-lg rounded-br-lg">
            <FileHeader
              component={component}
              activePath={activeFile?.path ?? ""}
              copied={copied}
              dirty={dirty}
              saving={saving}
              onCopy={handleCopy}
              onSave={dirty ? handleSave : undefined}
              onCancelEdit={dirty ? handleCancelEdit : undefined}
            />
            <ScrollArea className="min-h-0 flex-1 p-4">
              <CodeEditor
                code={displayContent}
                lang={activeFile?.path.split(".").pop() ?? "txt"}
                onChange={onSaveFile ? (val) => setEditContent(val) : undefined}
                readOnly={!onSaveFile}
              />
            </ScrollArea>
          </div>
        </ResizablePanel>
      </ResizablePanelGroup>
    </div>
  )
}


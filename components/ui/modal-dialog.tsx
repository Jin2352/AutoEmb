"use client";

import * as React from "react";
import * as Dialog from "@radix-ui/react-dialog";

interface ModalDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: React.ReactNode;
  size?: "default" | "wide";
  bodyClassName?: string;
  confirmText?: string;
  cancelText?: string;
  onConfirm?: () => void;
  confirmVariant?: "default" | "destructive";
}

export function ModalDialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  size = "default",
  bodyClassName,
  confirmText = "Confirm",
  cancelText = "Cancel",
  onConfirm,
  confirmVariant = "default",
}: ModalDialogProps) {
  const contentWidth = size === "wide" ? "max-w-[820px]" : "max-w-lg";
  const bodyClass =
    bodyClassName ?? (size === "wide" ? "max-h-[calc(100vh-156px)] overflow-auto p-4" : "max-h-[65vh] overflow-auto p-4");

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 h-full w-full bg-black opacity-40" />
        <Dialog.Content className={`fixed left-[50%] top-[50%] z-50 w-full ${contentWidth} translate-x-[-50%] translate-y-[-50%] px-4`}>
          <div className="rounded-md bg-white shadow-lg">
            <div className="flex items-center justify-between border-b p-4">
              <Dialog.Title className="text-lg font-medium text-gray-800">
                {title}
              </Dialog.Title>
              <Dialog.Close className="rounded-md p-2 text-gray-400 hover:bg-gray-100">
                <svg
                  xmlns="http://www.w3.org/2000/svg"
                  className="mx-auto h-5 w-5"
                  viewBox="0 0 20 20"
                  fill="currentColor"
                >
                  <path
                    fillRule="evenodd"
                    d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 010-1.414z"
                    clipRule="evenodd"
                  />
                </svg>
              </Dialog.Close>
            </div>
            {description && (
              <Dialog.Description className="px-4 pt-4 text-[15.5px] leading-relaxed text-gray-500">
                {description}
              </Dialog.Description>
            )}
            <div className={`text-gray-700 ${bodyClass}`}>{children}</div>
            <div className="flex items-center gap-3 border-t p-4">
              <Dialog.Close asChild>
                <button
                  className="rounded-md border px-6 py-2 text-gray-800 outline-none ring-offset-2 ring-indigo-600 focus:ring-2"
                  aria-label="Close"
                >
                  {cancelText}
                </button>
              </Dialog.Close>
            {onConfirm && (
              <button
                className={
                  confirmVariant === "destructive"
                    ? "rounded-md bg-red-600 px-6 py-2 text-white outline-none ring-offset-2 ring-red-600 focus:ring-2"
                    : "rounded-md bg-indigo-600 px-6 py-2 text-white outline-none ring-offset-2 ring-indigo-600 focus:ring-2"
                }
                onClick={() => {
                  onConfirm();
                  onOpenChange(false);
                }}
              >
                {confirmText}
              </button>
            )}
            </div>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}


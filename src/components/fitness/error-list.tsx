import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { CircleCheck, CircleAlert } from "lucide-react"
import { FORM_ERROR_LABEL } from "@/lib/constants"
import { cn } from "@/lib/utils"
import styles from "./training.module.css"

type Props = {
  errors: string[]
  isAnalyzing?: boolean
}

export function ErrorList({ errors, isAnalyzing = true }: Props) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>姿勢提醒</CardTitle>
      </CardHeader>
      <CardContent>
        {!isAnalyzing ? (
          <div className="rounded-xl bg-muted px-3 py-2 text-sm font-medium text-muted-foreground">
            目前暫停姿勢判定，追蹤恢復後會繼續分析。
          </div>
        ) : errors.length === 0 ? (
          <div
            className={cn(
              "flex items-center gap-2 rounded-xl bg-success/10 px-3 py-2",
              styles.success
            )}
          >
            <CircleCheck size={16} strokeWidth={2} />
            <span className="text-sm font-medium">姿勢標準，繼續保持！</span>
          </div>
        ) : (
          <ul className="space-y-2">
            {errors.map((err) => (
              <li
                key={err}
                className={cn(
                  "flex items-start gap-2 rounded-xl bg-warning/10 px-3 py-2",
                  styles.warning
                )}
              >
                <CircleAlert
                  size={16}
                  strokeWidth={2}
                  className="mt-0.5 shrink-0"
                />
                <span className="text-sm font-medium">
                  {FORM_ERROR_LABEL[err] ?? err}
                </span>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}

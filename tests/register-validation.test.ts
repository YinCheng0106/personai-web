import { describe, expect, it } from "vitest"

import {
  validateConfirm,
  validateEmail,
  validateName,
  validatePassword,
} from "@/lib/register-validation"

describe("registration validation", () => {
  it("rejects invalid fields and accepts a valid account", () => {
    expect(validateName("a")).not.toBeNull()
    expect(validateEmail("not-an-email")).not.toBeNull()
    expect(validatePassword("password")).not.toBeNull()
    expect(validateConfirm("Personai123", "different")).not.toBeNull()

    expect(validateName("王小明")).toBeNull()
    expect(validateEmail("user@personai.test")).toBeNull()
    expect(validatePassword("Personai123")).toBeNull()
    expect(validateConfirm("Personai123", "Personai123")).toBeNull()
  })

  it.each([
    ["", "請輸入顯示名稱。"],
    ["  \t", "請輸入顯示名稱。"],
    [" a ", "顯示名稱至少需要 2 個字元。"],
    ["ab", null],
    ["  王明  ", null],
    ["a".repeat(50), null],
    ["a".repeat(51), "顯示名稱不可超過 50 個字元。"],
  ])("preserves name boundaries for %j", (value, expected) => {
    expect(validateName(value)).toBe(expected)
  })

  it.each([
    ["", "請輸入 Email。"],
    ["  ", "請輸入 Email。"],
    ["personai.test", "Email 格式不正確，請確認後重新輸入。"],
    ["a@b", "Email 格式不正確，請確認後重新輸入。"],
    ["a b@example.test", "Email 格式不正確，請確認後重新輸入。"],
    ["a@@example.test", "Email 格式不正確，請確認後重新輸入。"],
    ["  user+test@personai.test  ", null],
  ])("preserves email trimming and messages for %j", (value, expected) => {
    expect(validateEmail(value)).toBe(expected)
  })

  it.each([
    ["", "請輸入密碼。"],
    ["Abc1234", "密碼至少需要 8 個字元。"],
    ["12345678", "密碼需包含至少一個英文字母。"],
    ["abcdefgh", "密碼需包含至少一個數字。"],
    ["中文中文中文12", "密碼需包含至少一個英文字母。"],
    ["abcdefg1", null],
    ["ABCDEFG1", null],
    [" a12345 ", null],
  ])(
    "preserves password rules and error precedence for %j",
    (value, expected) => {
      expect(validatePassword(value)).toBe(expected)
    }
  )

  it.each([
    ["", "", "請再次輸入密碼。"],
    ["Personai123", "", "請再次輸入密碼。"],
    ["Personai123", "personai123", "兩次輸入的密碼不一致。"],
    ["Personai123", "Personai123 ", "兩次輸入的密碼不一致。"],
    ["Personai123", "Personai123", null],
    [" a12345 ", " a12345 ", null],
  ])(
    "preserves exact confirmation matching for %j / %j",
    (password, confirm, expected) => {
      expect(validateConfirm(password, confirm)).toBe(expected)
    }
  )
})

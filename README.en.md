# NVDA-largePrint
# Large Print

[中文說明](README.md)

An add-on for the NVDA screen reader. It redraws what NVDA is speaking in large print.

When a magnifier zooms in a lot, text gets blurry because it is enlarging characters that were only a dozen or so pixels tall. Large Print does not zoom the screen. It draws the text again, in the font and size you choose, so it stays sharp however big it gets. It is meant for people with low vision who use NVDA.

![Typing Chinese with Zhuyin in Word: Large Print shows the whole line "今天天氣很好，很適合" with the character being chosen, "合", highlighted. The next line lists the candidates 1合 2和 3何 4河 5核 6盒 7荷 with the selected one highlighted, and the status line at the top shows the related word "合作" in small text.](pic/type.jpg)

## Features

* **Follows speech**: the large print shows the sentence NVDA is speaking. During say all (NVDA+Down arrow) it moves along with the speech.
* **Whole line in edit fields**: when you type (including with an input method) or move with the arrow keys, NVDA speaks only one character, but Large Print shows the whole line the caret is on. The character at the caret is highlighted; at the end of a line a caret bar is drawn. Typos, deletions and spaces are shown as they are in the text. Characters that an input method has not committed yet are shown underlined in that line, the same way a braille display shows them. Password fields are not shown.
* **IME candidates**: while you choose a candidate in a Chinese input method, the line from your document stays on top and the next line lists the candidates on the current page with their numbers. The selected candidate is highlighted, and the list scrolls with it.
* **Original text**: it shows the text as it appears on screen, not the words a speech dictionary replaced so that the synthesizer pronounces them correctly.
* **Content and position information kept apart**: the large print holds only the content. Information such as "heading level 2", "row 2", "column 3", "button" or "checked" goes in a line of small text at the top of the window (the status line), so you can see where you are without it taking up space. NVDA's own messages are not shown.
* **Page through and review**: content that does not fit can be paged through, and you can go back to earlier sentences (up to 200). When speech reaches the text on the next page, the page turns by itself (no need to leave the mouse to press a key when it points at a long paragraph); when you turn pages yourself, the page can be read aloud. In a document, moving past the newest sentence reads the next line.
* **Stays out of the way**: the window never takes the focus and mouse clicks pass through it, so you keep using your programs as usual. Its height follows the amount of text, and it can move itself away from the focus.
* **Mouse tracking**: when NVDA's mouse tracking is on (NVDA+M), whatever the mouse points at is shown in large print too, even while the focus is in an edit field. When the mouse moves into the large print window, the window moves to the other half of the screen so it does not cover what you are pointing at.
* **Works with NVDA's magnifier**: while Large Print is shown, NVDA's magnifier is paused (otherwise it would magnify the large print and blur it again). It resumes when Large Print is hidden. This can be turned off in the settings.
* **Zhuyin for Chinese characters** (a setting): Zhuyin (Bopomofo) is drawn vertically to the right of each character, as in Taiwanese school books. For characters with several readings, the reading is chosen from the context. See *Zhuyin* below.

![Reading a GitHub page with NVDA: the sentence being spoken is shown in large yellow-on-black text across the middle of the screen, semi-transparent, with the original web page visible behind it.](pic/read.jpg)

## Add-on or standalone app?

Large Print comes in two forms: this NVDA add-on, and the [standalone app (LargePrint)](https://github.com/hurthuang/LargePrint) for people who do not use NVDA.

| | Add-on (this one) | Standalone app |
|---|---|---|
| Shows | What NVDA speaks | The line under the mouse, or the line with the caret while typing |
| For | Students who use NVDA and want large print with speech | Mouse users with low vision who do not use NVDA |
| Sound | NVDA speaks | Silent by default; speaks only on a hotkey |
| Only in this one | Follows say all, review earlier sentences, heading and table position information | Outline on the original text, reading ruler, composition magnifier |

If you use NVDA, the add-on is enough: with NVDA's mouse tracking on (NVDA+M), text under the mouse is shown in large print too. Do not run both at once, or you get two large print windows; when the standalone app finds the add-on running, it offers to close itself.

## Requirements

* NVDA 2026.1 or later; tested with 2026.3.
* The interface is in English and Traditional Chinese (it follows NVDA's language).

## Input gestures

These can be changed in NVDA's **Input gestures** dialog (category: `Large Print`).

* `NVDA + Shift + Z`: show or hide Large Print
* `NVDA + Shift + L`: lock Large Print on what it shows now, so later speech and typing do not replace it (for example, to keep a question in view while answering in another window); press again to unlock. While locked, the status line says so and PageUp/PageDown only turn pages within the locked item
* `NVDA + Shift + K`: show or hide Zhuyin beside Chinese characters (same as the setting)

The following keys work only while Large Print is shown. When it is hidden, they keep their usual NVDA functions (such as the magnifier's).

* `NVDA + Shift + Page Down`: next (next page; on the last page, the next sentence)
* `NVDA + Shift + Page Up`: previous (previous page; on the first page, the previous sentence)
* `NVDA + Alt + ]` and `NVDA + Alt + [`: same as Page Down and Page Up (easier on laptops, where Page Up/Page Down need Fn)
* `NVDA + Shift + =`: bigger text
* `NVDA + Shift + -`: smaller text

While Large Print is shown, pressing the NVDA key or Shift on its own does not stop or pause speech. Press Control to stop speech.

## Settings

NVDA menu → Preferences → Settings → **Large Print**:

1. **Position**:
   * **Automatic** (default): at the top when the focus is in the lower half of the screen, and at the bottom otherwise.
   * **Follow the focus**: just below the focused line, or above it if there is no room below.
   * **Always at the top**, **Always at the bottom**.
   * **Display**: the primary display (default), the display with the focus, or a particular display (such as an external monitor or interactive whiteboard in class). If that display is disconnected, the primary display is used.
2. **Maximum height (percent of the screen)**: the window never grows taller than this; longer text is split into pages.
3. **Text size (pixels)**.
   * **Line spacing**: the height of a line as a percentage of the text height (100 to 300, default 115). Larger values make it easier not to lose your place.
   * **Character spacing**: extra space after each character, as a percentage of the text size (0 to 100, default 0). Useful when crowded characters are hard to tell apart.
4. **Font**: Microsoft JhengHei by default. **Bold** can be turned on.
   * **Show Zhuyin (Bopomofo) beside Chinese characters** (off by default): the large print uses the bundled Zhuyin font (the status line does not).
5. **Colors**: yellow on black (default), white on black, green on black, black on white, black on yellow, white on blue, or **Custom**.
   * **Custom text color**, **Custom background color**: available when Colors is Custom. The button shows the current color (such as #FFFF00) and opens the Windows color dialog. If the contrast is below 3:1, you are asked before the settings are saved.
   * **Opacity**: 50 to 100 (default 80; 100 is fully opaque). Lower values let you see the screen behind the window; the text fades along with the background.
6. **Heading levels, table rows and columns and other position information**: in the status line (default), hidden, or with the content.
7. **While choosing IME candidates, show**:
   * **Candidates and their numbers** (default): the document line on top and, below it, the candidates on this page, such as "1家　2加　3佳…". The selected one is highlighted, and the list scrolls with it when it does not fit on one line. The first related word of the selected candidate (such as "加油的加") appears in small text in the status line.
   * **Candidates and related words**: the second line shows what NVDA speaks (such as "2 加油的加，加工，參加…").
8. **Read the page aloud when turning pages** (on by default).
   * **Turn pages automatically as speech reaches them** (on by default): when a sentence needs several pages, Large Print turns to whichever page speech is reading. Once you turn a page yourself, that sentence is no longer turned automatically. Nothing turns automatically when speech is off.
9. **Show Large Print when NVDA starts** (off by default).
10. **Pause NVDA's magnifier while Large Print is shown** (on by default): when off, Large Print leaves the magnifier alone; turn it off yourself to read the large print. If this NVDA version's magnifier cannot be paused automatically, you are told once when Large Print is shown.
11. **Check for updates** button.

## Zhuyin

With **Show Zhuyin (Bopomofo) beside Chinese characters** on, the large print uses the Bpmf Iansui font, which draws Zhuyin to the right of each character. The font is bundled with the add-on and is only loaded for NVDA; nothing is installed. If the option is off, the font and the dictionary are not loaded at all; they only make the download about 4.5 MB.

![Reading the 1.1.0 release notes on GitHub with NVDA: the sentence is shown in large yellow-on-black text with Zhuyin drawn vertically to the right of each Chinese character, for example 設 (ㄕㄜˋ), 定 (ㄉㄧㄥˋ), 新 (ㄒㄧㄣ), 增 (ㄗㄥ). The status line at the top right shows "第 1／2 頁" (page 1/2) in small text. The web page is visible behind it.](pic/bpmf.png)

* For characters with several readings, the reading comes from a list of words based on the Ministry of Education's polyphone standard, then from word segmentation with the McBopomofo dictionary, and otherwise the most common reading is used.
* The marking follows Taiwanese primary school books: 一 is marked with its changed tone (一條, 一大張), 不 with its original tone; 和 as a conjunction is ㄏㄢˋ; 得 after a verb (覺得, 跑得快) and 地 in 慢慢地 are neutral tone.
* Checked against about 370 polyphones in a grade 2 Chinese textbook (Nan I, first semester): about 98% correct. Some readings will still be wrong; please report them on GitHub Issues.

## Updates

After NVDA starts, the add-on checks GitHub once in the background for a newer version. It asks whether to download and install only when there is one, and otherwise says nothing. You can also check by hand with the **Check for updates** button in the settings (you can assign a gesture to it in Input gestures). If you installed the add-on from the NVDA Add-on Store, updates are left to the store and the add-on does not check by itself.

## Known limitations

* Windows Magnifier is not paused; if it is on, it magnifies the large print too.
* If you go back to an earlier sentence during say all, say all does not continue from there.

## License

GPL v2. See [LICENSE](LICENSE).

The Zhuyin font and data (`globalPlugins/largePrint/core/zhuyin/`, see README.txt there):

* Bpmf Iansui by ButTaiwan ([bpmfvs](https://github.com/ButTaiwan/bpmfvs)): SIL Open Font License 1.1
* Reading table and polyphone word list: from bpmfvs, Apache License 2.0
* Dictionary: from [McBopomofo](https://github.com/openvanilla/McBopomofo), MIT License

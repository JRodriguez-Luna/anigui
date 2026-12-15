// AniGUI 3.0 design tokens, all in one place (design/3.0: README "Tokens", DESIGN.md "UI system").
// A restyle is this file. A holiday package swaps the five tokens apply() takes (set from Python:
// ui/holiday_package.theme_tokens).
pragma Singleton
import QtQuick

QtObject {
    // -- colours -------------------------------------------------------------------------------
    readonly property color playerBg: "#08090B"
    readonly property color bg: "#0E0F13"
    readonly property color bg2: "#121318"
    readonly property color surface1: "#1A1C22"
    readonly property color surface2: "#1C1E25"
    readonly property color surface3: "#1F2128"
    readonly property color surface4: "#24262E"
    readonly property color line: "#2A2C34"
    readonly property color line2: "#3A3D47"
    readonly property color text: "#EDEEF1"
    readonly property color textSecondary: "#A3A6B0"
    readonly property color textMuted: "#8A8E9A"
    readonly property color white: "#FFFFFF"
    property color accent: "#FF7A3D"                      // AniGUI orange (or yours); a holiday's swaps in
    property color textOnAccent: "#1A0E07"
    property color holidayChipFill: Qt.rgba(63 / 255, 166 / 255, 107 / 255, 0.14)   // the countdown button
    property color holidayChipLine: Qt.rgba(63 / 255, 166 / 255, 107 / 255, 0.40)
    property color holidayChipText: "#BFE6CF"

    function apply(tokens) {
        accent = tokens.accent
        textOnAccent = tokens.textOnAccent
        holidayChipFill = tokens.holidayChipFill
        holidayChipLine = tokens.holidayChipLine
        holidayChipText = tokens.holidayChipText
    }

    // glass (frosted pills over the picture)
    readonly property color glassFill: Qt.rgba(30 / 255, 32 / 255, 38 / 255, 0.42)
    readonly property color glassLine: Qt.rgba(1, 1, 1, 0.16)
    readonly property real glassBlur: 20
    readonly property color hover: Qt.rgba(1, 1, 1, 0.12)

    // -- type ------------------------------------------------------------------------------------
    // Inter: the copy AniGUI brings (ui/qml/AniGUI/fonts, "Inter Variable"), else an installed
    // one, else the system font
    readonly property string font: Qt.fontFamilies().indexOf("Inter Variable") >= 0 ? "Inter Variable"
                                 : Qt.fontFamilies().indexOf("Inter") >= 0 ? "Inter"
                                 : Qt.application.font.family
    readonly property int size12: 12
    readonly property int size13: 13
    readonly property int size14: 14                      // player pills (Player.html)
    readonly property int size15: 15
    readonly property int size20: 20
    readonly property int size28: 28
    readonly property int size40: 40

    // -- space and shape -----------------------------------------------------------------------
    readonly property int grid: 4
    readonly property int radiusS: 6
    readonly property int radiusM: 10
    readonly property int radiusL: 16
    readonly property int iconButton: 44
    readonly property int iconButtonRadius: 12
    readonly property int icon: 20
    readonly property real iconStroke: 1.8

    // -- motion ----------------------------------------------------------------------------------
    readonly property int hoverMs: 120
    readonly property int stateMs: 200
    readonly property int pageMs: 320
    readonly property int easing: Easing.OutCubic          // one curve for everything
    property bool reduceMotion: false

    // -- the top bar (design/3.0/screens/Main.html header; colours above: bg2, surface1, surface4) --
    readonly property int topBarHeight: 56
    readonly property int topBarTab: 14                    // a tab's side padding
    readonly property int topBarButton: 36
    readonly property int topBarIcon: 18
    readonly property int searchWidth: 260
    readonly property int searchWidthOpen: 380            // on the Search screen (Search.html)
    readonly property int searchHeight: 38
    readonly property int chipHeight: 34
    readonly property color privateFill: Qt.rgba(140 / 255, 100 / 255, 1, 0.22)      // 2.x's Private mode pill
    readonly property color privateLine: Qt.rgba(160 / 255, 130 / 255, 1, 0.5)
    readonly property color privateText: "#E2D8FF"

    // -- the player --------------------------------------------------------------------------------
    readonly property int controlsHideMs: 2500
    readonly property int gradientHeight: 240
    readonly property color gradientBottom: Qt.rgba(0, 0, 0, 0.62)
    readonly property color seekTrack: Qt.rgba(1, 1, 1, 0.28)
    readonly property color seekBuffered: Qt.rgba(1, 1, 1, 0.32)
    readonly property color seekSegment: Qt.rgba(1, 1, 1, 0.45)
    readonly property color timeText: Qt.rgba(1, 1, 1, 0.86)
    readonly property color subtitleText: Qt.rgba(1, 1, 1, 0.72)
    readonly property color placeholderText: "#6E7280"

    // -- the show page (Show.html) -------------------------------------------------------------------
    readonly property int size11: 11                      // badges on a still ("New", "Filler")
    readonly property int size34: 34                      // the show's title
    readonly property int pagePad: 32                     // left and right of everything on the page
    readonly property int headerTop: 60                   // room for Back above the cover
    readonly property int headerBottom: 24
    readonly property int coverWidth: 160
    readonly property int coverHeight: 240
    readonly property int buttonHeight: 44
    readonly property int buttonRadius: 12
    readonly property int pillHeight: 28
    readonly property color pillFill: Qt.rgba(1, 1, 1, 0.08)
    readonly property color pillText: "#C9CBD2"
    readonly property color segmentOn: Qt.rgba(1, 1, 1, 0.16)
    readonly property int tabsHeight: 52
    readonly property int stickyHeight: 56
    readonly property int tileGap: 16
    readonly property int tileMinWidth: 200
    readonly property int tileRowGap: 20
    readonly property int tileText: 42                    // the label and title under a still
    readonly property color watchedBar: "#5C606B"
    readonly property color scrim: Qt.rgba(0, 0, 0, 0.35) // over a still you point at
    readonly property color filler: "#E9B44C"
    readonly property color fillerText: "#2B1D04"
    readonly property color recap: "#4A4A58"
    readonly property color recapText: "#E4E4EC"
    readonly property color mature: "#C0392B"
    readonly property color good: "#3DD68C"
    readonly property color star: "#F5C04A"
    readonly property int busyDelayMs: 400                // "Starting…" only after this (Loading.html)
    readonly property int bowMs: 760                      // holiday: the bow out of In library, start to end

    // -- Home (Main.html) ----------------------------------------------------------------------------
    readonly property int size18: 18                      // a row's title
    readonly property int pageTop: 28                     // above the hero, and below the last row
    readonly property int sectionGap: 28                  // between the hero and each row
    readonly property int heroHeight: 220
    readonly property color heroFill: "#1B1D24"
    readonly property int heroInset: 32                   // the hero's text from its left edge
    readonly property int heroBottom: 28                  // and from its bottom
    readonly property color heroScrim: Qt.rgba(14 / 255, 15 / 255, 19 / 255, 0.82)   // behind the text, over the art
    readonly property color outlineFill: Qt.rgba(1, 1, 1, 0.10)       // Details and + on the hero
    readonly property int rowHeaderGap: 12
    readonly property int cardGap: 16
    readonly property int wideColumns: 5                  // Continue watching
    readonly property int posterColumns: 8                // Trending and the rows under it
    readonly property color progressTrack: Qt.rgba(1, 1, 1, 0.15)

    // -- Search (Search.html; the page's padding is pageTop and pagePad) -----------------------------
    readonly property int searchGap: 24                   // between your shows and AniList's
    readonly property int searchTitleGap: 10              // a section's title to its cards
    readonly property int libraryColumns: 3
    readonly property int libraryGap: 12
    readonly property int libraryCardPad: 10
    readonly property int libraryCardRadius: 12
    readonly property color libraryCardFill: "#15161B"
    readonly property int libraryCoverWidth: 48
    readonly property int libraryCoverHeight: 72
    readonly property int libraryCoverGap: 14             // the cover to the title
    readonly property int posterTextGap: 6                // AniList's posters to their titles
    readonly property color skeleton: "#17181D"           // a card's place while AniList answers
    readonly property int skeletonGap: 8
    readonly property int skeletonBarRadius: 4
    readonly property int focusRing: 2                    // around the card the arrow keys are on

    // -- Library (Library.html; the page's padding is pageTop and pagePad, its grid posterColumns) --
    readonly property int libraryRowGap: 20               // the title, the chips and the grid
    readonly property int libraryChip: 36                 // a list chip's height
    readonly property int libraryChipPad: 14
    readonly property int libraryChipGap: 8
    readonly property color libraryChipFill: Qt.rgba(1, 1, 1, 0.06)
    readonly property int libraryTool: 36                 // Sort and Filter
    readonly property int libraryToolPad: 12
    readonly property int libraryToolIcon: 16
    readonly property int libraryCardGap: 20              // between rows of posters (columns: cardGap)
    readonly property int libraryLineGap: 6               // a poster's title to its progress

    // -- Library's Filter panel and "+" chip (Library-More.html) ------------------------------------
    readonly property int panelWidth: 380
    readonly property int panelPad: 18
    readonly property int panelRadius: 14
    readonly property int panelGap: 14                    // between its sections, and below the Filter button
    readonly property color panelFill: "#17181D"
    readonly property color panelShadow: Qt.rgba(0, 0, 0, 0.55)
    readonly property int panelShadowY: 18
    readonly property int panelShadowBlur: 48
    readonly property int filterChip: 30
    readonly property int filterChipPad: 12
    readonly property int filterChipGap: 6
    readonly property int checkBox: 16
    // the accent, lighter: text on a ticked chip, and the Filter button while filters are on
    readonly property color accentText: Qt.tint(accent, Qt.rgba(1, 1, 1, 0.42))
    readonly property color accentTint: Qt.rgba(accent.r, accent.g, accent.b, 0.14)
    readonly property color accentTintLight: Qt.rgba(accent.r, accent.g, accent.b, 0.10)
    readonly property color accentLink: Qt.tint(accent, Qt.rgba(1, 1, 1, 0.1))

    // -- Stats › History (Stats-History.html; the header above it is ui/stats_view.py's) ------------
    readonly property int historyGap: 32                  // the timeline to Moments
    readonly property int historyHeadGap: 10              // a column's heading to what's under it
    readonly property int momentsWidth: 500
    readonly property int momentsGap: 14
    readonly property int historyRowPadX: 10              // a timeline row (Stats-History.html .row)
    readonly property int historyRowPadY: 8
    readonly property int historyRowGap: 2
    readonly property int historyCoverWidth: 32
    readonly property int historyCoverHeight: 46
    readonly property color historyDay: "#C9CBD2"
    readonly property color rowHover: "#17181D"

    // -- Browse (Browse.html; its sides are pagePad, its grid and pickers Library's) ----------------
    readonly property int browseTop: 20                   // above ‹ Home
    readonly property int browseGap: 14                   // ‹ Home, the title, the genres, the pickers, the grid
    readonly property int browseChip: 32                  // a genre
    readonly property int browseChipPad: 13
    readonly property int browseSeg: 30                   // a season in the switch
    readonly property int browseSegPad: 12
    readonly property int browseSegRadius: 7
    readonly property int browseSegInset: 3               // the switch's padding around its seasons
    readonly property color browseSegFill: "#17181D"
    readonly property int browsePickGap: 10               // the switch, Year and Format
}

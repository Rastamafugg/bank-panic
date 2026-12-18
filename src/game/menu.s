        pragma nodollarlocal,6809
        include "dp.inc"
        include "phase3_game.inc"
        setdp $00
        org $8000
        jmp initialize
        jmp dispatch
initialize
        ldx #defaults
        ldy #P6_OPTIONS
        ldb #9
init_option
        lda ,x+
        sta ,y+
        decb
        bne init_option
        tst VISITOR_TEST_MODE
        bne handled
title
        clr P6_INTERACTIVE
        lda #1
open
        sta P6_CARD
        lda #7
        sta GAME_STATE
        clr LIFECYCLE_PAINT
        clr P6_ROW
        clr P6_CURSOR
        clr P6_DEMO
        clr P6_SOUND_OFF
        clr P6_OVER
        clr P6_REPEAT
        clr P6_INPUT
        clr SCROLL_REMAINING
        clr EDGE_PENDING
        clr COMP_STAGE
        clr INPUT_ACTION_PENDING
        clr INPUT_MOVE_PENDING
        clr AUDIO_EVENT
        clr AUDIO_ALARM
        lda #$fe
        sta AUDIO_PENDING_MUSIC
        inc AUDIO_MUSIC_SEQUENCE
        lda AUDIO_SFX_SEQUENCE
        sta AUDIO_SEEN_SFX
        lda P6_CARD
        deca
        lsla
        ldx #times
        ldd a,x
        std P6_TIME
handled
        orcc #1
        rts
times   fdb P6_TITLE_TIME,0,0,0,P6_LEVEL_TIME,300,1800
dispatch
        tst P6_DEMO
        lbne demonstration
        tst P6_CARD
        lbne card
        lda GAMEOVER_UNROLLED
        cmpa #2
        lbne hold_banner
        tst GAMEOVER_STEP
        lbne play
        tst P6_RANK
        lbeq rankings
        ; Capture the elapsed play time before opening the editor. The
        ; arcade layout has room for one minute digit and two seconds.
        ldx P6_RANK
        ldd P6_TIME
        cmpd #36000
        blo time_digits
        ldd #35999
time_digits
        ldy #3600
        lbsr quotient
        sta 11,x
        ldd P6_TIME
        ldy #600
        lbsr quotient
        sta 12,x
        ldd P6_TIME
        ldy #60
        lbsr quotient
        sta 13,x
        clr 8,x
        lda #65
        sta P6_LETTERS
        sta P6_LETTERS+1
        sta P6_LETTERS+2
        lda #7
        lbra open
hold_banner
        lda GAMEOVER_STEP
        cmpa #6
        lblo play
        inc P6_OVER
        lda P6_OVER
        cmpa #180
        lblo play
        lda #2
        sta GAMEOVER_UNROLLED
        clr GAMEOVER_TICK
        lbra play
card
        lda SCROLL_SPEED_OPT
        sta P6_OPTIONS+7
        lda EASY_MODE_OPT
        sta P6_OPTIONS+8
        lda P6_CARD
        cmpa #7
        bne direct_keys
        lda INPUT_HELD
        anda #$c3
        beq release
        tst INPUT_EDGE
        bne first_press
        dec P6_REPEAT
        bne direct_keys
        ldb #8
        stb P6_REPEAT
        bra repeat_keys
first_press
        lda #32
        sta P6_REPEAT
        bra direct_keys
release
        clr P6_REPEAT
direct_keys
        lda INPUT_EDGE
repeat_keys
        sta P6_KEYS
        beq timer
        lda P6_CARD
        cmpa #6
        lbeq title
        cmpa #7
        lbeq initials
        cmpa #5
        lbeq level
        cmpa #2
        lbeq options
        lbhi title
        lda #1
        sta P6_INTERACTIVE
        lda P6_KEYS
        bita #32
        beq select_title
        lda P6_CURSOR
        lbeq levels
        inca
        lbra open
select_title
        ldb #4
select_row
        ldx #P6_CURSOR
        lbsr change
        bra paint
timer
        lda P6_CARD
        cmpa #7
        beq countdown
        tst P6_INTERACTIVE
        bne paint
countdown
        ldd P6_TIME
        beq paint
        subd #1
        std P6_TIME
        bne paint
        lda P6_CARD
        cmpa #1
        beq levels
        cmpa #5
        lbeq demo_start
        cmpa #7
        lbeq commit
        lbra title
levels
        lda #5
        lbra open
paint
        lbsr paint_row
        lbsr paint_row
        lbra handled
options
        lda P6_KEYS
        bita #$c0
        beq edit
        ldb #10
        bra select_row
edit
        lda P6_CURSOR
        cmpa #9
        lbeq title
        ldx #counts
        ldb a,x
        ldx #P6_OPTIONS
        leax a,x
        bsr change
        lda P6_OPTIONS+7
        sta SCROLL_SPEED_OPT
        lda P6_OPTIONS+8
        sta EASY_MODE_OPT
        bra paint
change
        stb P6_LIMIT
        lda ,x
        ldb P6_KEYS
        bitb #$41
        beq advance
        deca
        bpl save
        lda P6_LIMIT
        deca
        bra save
advance
        inca
        cmpa P6_LIMIT
        blo save
        clra
save
        sta ,x
        rts
initials
        lda P6_KEYS
        bita #32
        bne accept
        ldx #P6_LETTERS
        lda P6_CURSOR
        leax a,x
        lda ,x
        suba #65
        sta ,x
        ldb #26
        bsr change
        lda ,x
        adda #65
        sta ,x
        bra paint
accept
        inc P6_CURSOR
        lda P6_CURSOR
        cmpa #3
        lblo paint
commit
        ldx P6_RANK
        ldd P6_LETTERS
        std 8,x
        lda P6_LETTERS+2
        sta 10,x
rankings
        clr P6_INTERACTIVE
        lda #6
        lbra open
level
        tst P6_INTERACTIVE
        lbeq title
        lda P6_KEYS
        bita #32
        bne start
        ldx #P6_OPTIONS+3
        ldb #3
        bsr change
        lbra paint
demo_start
        inc P6_DEMO
        lda P6_OPTIONS+4
        sta P6_SOUND_OFF
        ldx #transitions
        stx P6_PTR
        clr P6_PREV
start
        ldd #424
        std SCROLL_BYTE
        std DRAW_SCROLL
        std FRONT_SCROLL
        clr SLICE
        clr P6_CARD
        clr INPUT_ACTION_PENDING
        clr INPUT_MOVE_PENDING
        clr P3_HUD_READY
        jsr P3_NEW_GAME
        ldd VBLANK_COUNT
        std P6_TIME
        tst P6_DEMO
        beq start_options
        ldd #0
        std P6_TIME
start_options
        lda P6_OPTIONS+2
        lsla
        lsla
        lsla
        lsla
        sta DIP_OPTIONS
        lda #3
        ldb #1
        tst P6_DEMO
        bne set_round
        adda P6_OPTIONS+1
        ldb P6_OPTIONS+3
        ldx #levels_table
        ldb b,x
set_round
        sta GAME_LIVES
        stb GAME_ROUND
        addb P6_OPTIONS
        stb GAME_DIFFICULTY
        jsr GAME_RESET_ROUND
        lda #6
        jsr GAME_SCREEN
        lbra handled
levels_table fcb 1,3,6
demonstration
        tst INPUT_HELD
        lbne title
        clr INPUT_EDGE
        clr INPUT_MOVE_PENDING
        clr INPUT_ACTION_PENDING
        ldd P6_TIME
        addd #1
        std P6_TIME
        cmpd #P6_EVENT6
        lbhs rankings
        cmpd #P6_EVENT0
        beq scripted_hit
        cmpd #P6_EVENT2
        beq scripted_hit
        cmpd #P6_EVENT4
        beq scripted_hit
        cmpd #P6_EVENT1
        beq finish_hit
        cmpd #P6_EVENT3
        beq finish_hit
        cmpd #P6_EVENT5
        beq finish_hit
        ldx P6_PTR
        cmpd ,x
        blo demo_emit
        ldb 2,x
        leax 3,x
        stx P6_PTR
        clra
        cmpb #255
        beq latch
        ldx #scripts
        abx
        abx
        lda ,x
        tfr a,b
        anda #2
        bitb #8
        beq demo_right
        ora #1
demo_right
        andb #$70
        lsrb
        lsrb
        pshs b
        ora ,s+
latch
        sta P6_INPUT
        bra demo_emit
scripted_hit
        clr P6_INPUT
        lda #1
        sta FAILURE_REASON
        lda #4
        jsr GAME_SCREEN
        lbra handled
finish_hit
        clr LIFECYCLE_TIMER
        bra play
demo_emit
        lda GAME_STATE
        cmpa #4
        bne demo_keys
        lda HIT_STAGE
        cmpa #3
        bne play
        lda #2
        sta LIFECYCLE_TIMER
        bra play
demo_keys
        lda P6_INPUT
        sta INPUT_HELD
        eora P6_PREV
        anda INPUT_HELD
        sta INPUT_EDGE
        anda #$1c
        sta INPUT_ACTION_PENDING
        lda INPUT_HELD
        sta P6_PREV
play
        andcc #$fe
        rts
        include "cards.inc"
rows    includebin "cards.bin"
paint_row
        lda P6_CARD
        deca
        ldb #28
        mul
        addb P6_ROW
        ldx #card0
        abx
        lda ,x
        ldb #32
        mul
        ldx #rows
        leax d,x
        ldy #buffer
copy_row
        ldd ,x++
        std ,y++
        clr 30,y
        clr 31,y
        cmpy #buffer+32
        blo copy_row
        lbsr overlay
        lda P6_ROW
        lsra
        lsra
        sta GIME_PAR+1
        lda P6_ROW
        anda #3
        lsla
        lsla
        lsla
        adda #$20
        clrb
        tfr d,x
        ldy #buffer
column
        lda 32,y
        bne glyph
        lda ,y+
        ldb #16
        stb GIME_PAR+5
        ldb #32
        mul
        adda #$a0
        bra blit
glyph
        ldb #28
        stb GIME_PAR+5
        leay 1,y
        deca
        ldb #32
        mul
        adda #$b3
blit
        tfr d,u
        include "card_blit.inc"
        leax 4,x
        cmpy #buffer+32
        lblo column
        inc P6_ROW
        lda P6_ROW
        cmpa #28
        blo painted
        clr P6_ROW
painted
        lda #1
        sta FRAME_READY
        rts
buffer equ P6_ROW_BUFFER
overlay
        lda P6_CARD
        cmpa #1
        lbeq title_row
        cmpa #2
        lbeq option_row
        cmpa #5
        beq level_row
        cmpa #6
        lbeq rank_row
        cmpa #7
        lbne done
        lda P6_ROW
        cmpa #19
        bne initials_text
        ldx #buffer+12
        lda P6_CURSOR
        ldb card0_cursor
        stb a,x
        rts
initials_text
        cmpa #18
        lbne rank_row
        ldx #P6_LETTERS
        ldy #buffer+32+12
        ldb #3
        lbra text
level_row
        lda P6_ROW
        cmpa #8
        lbne done
        ldb P6_OPTIONS+3
        ldx #positions
        lda b,x
        ldx #buffer
        ldb card0_cursor
        stb a,x
        rts
positions fcb 7,15,24
title_row
        lda P6_ROW
        cmpa #17
        bne title_cursor
        clr buffer+8
title_cursor
        lda P6_CURSOR
        lsla
        adda #17
        cmpa P6_ROW
        lbne done
        lda card0_cursor
        sta buffer+8
        rts
option_row
        lda P6_ROW
        suba #6
        blo done
        lsra
        bcs done
        cmpa #9
        bhi done
        tsta
        bne opt_cursor
        clr buffer+1
opt_cursor
        cmpa P6_CURSOR
        bne opt_text
        ldb card0_cursor
        stb buffer+2
opt_text
        cmpa #9
        beq done
        ldx #P6_OPTIONS
        ldb a,x
        ldx #offsets
        addb a,x
        lda #8
        mul
        ldx #strings
        leax d,x
        ldy #buffer+32+21
        ldb #8
text
        lda ,x+
        cmpa #32
        beq space
        cmpa #65
        blo number
        suba #65
        adda #13
        bra put
number
        suba #48
        adda #1
        bra put
space
        lda #12
put
        sta ,y+
        decb
        bne text
done
        rts
rank_row
        lda P6_ROW
        cmpa #27
        bne score_lines
        ; TIME at the bottom of both cards follows the live countdown.
        ldd P6_TIME
        ldx #0
seconds
        cmpd #60
        blo display_seconds
        subd #60
        leax 1,x
        bra seconds
display_seconds
        tfr x,d
        ldy #buffer+32+17
        bra two_digits
score_lines
        suba #6
        lblo done
        lsra
        lbcs done
        cmpa #10
        lbhs done
        ldb #16
        mul
        ldx #HIGH_SCORE_TABLE
        abx
        ldy #buffer+32+6
        ldb #7
score
        lda ,x+
        adda #1
        sta ,y+
        decb
        bne score
        ; X now points to record byte 7 (level), followed by initials
        ; at 8..10 and elapsed M:SS digits at 11..13.
        lda 4,x
        inca
        sta buffer+32+21
        ldd 5,x
        addd #$0101
        std buffer+32+23
        ldb ,x+
        cmpb #99
        bls show_level
        ldb #99
show_level
        ldy #buffer+32+27
        bsr two_digits
        tst ,x
        lbeq done
        ldy #buffer+32+15
        ldb #3
        lbra text
two_digits
        lda #1
tens
        cmpb #10
        blo units
        subb #10
        inca
        bra tens
units
        incb
        std ,y
        rts
quotient
        sty P6_DIVISOR
        clr P6_LIMIT
divide_time
        cmpd P6_DIVISOR
        blo remainder
        subd P6_DIVISOR
        inc P6_LIMIT
        bra divide_time
remainder
        std P6_TIME
        lda P6_LIMIT
        rts

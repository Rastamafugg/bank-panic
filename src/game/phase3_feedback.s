; Live overlays are admitted only after a stationary compositor slice finishes.
; All stores wrap the byte column, independently of the ring row address.
PHASE3_FEEDBACK
        tst GAME_STATE
        lbne feedback_done
        tst LIFECYCLE_PAINT
        lbne feedback_done
        tst COMP_STAGE
        lbne feedback_done
        tst SCROLL_REMAINING
        lbne feedback_done
        lda #3
        sta FEEDBACK_REMAIN
feedback_scan
        inc FEEDBACK_SLOT
        lda FEEDBACK_SLOT
        cmpa #3
        blo feedback_slot_ready
        clra
        sta FEEDBACK_SLOT
feedback_slot_ready
        adda ACTIVE_DOOR_BASE
        cmpa #12
        blo feedback_door_ready
        suba #12
feedback_door_ready
        ldb #24
        mul
        ldx #DOOR_STATE
        leax d,x
        lda 8,x
        cmpa #2
        lbne feedback_try_next
        lda 1,x
        cmpa #5
        beq feedback_down
        cmpa #2
        lbne feedback_try_next
        ; Fallen posters need every four-frame overlay admission. Drawing
        ; timers retain the alternate teller slice while the robber is live.
        lda GAME_TICK+1
        bita #4
        lbne feedback_try_next
        tst 17,x
        lbeq feedback_try_next
        lda #$BB
        bra feedback_value
feedback_down
        lda #$FF
feedback_value
        sta FEEDBACK_COLOR
        ; Keep the reveal height across text helpers, which consume X.
        lda 4,x
        cmpa #57
        blo feedback_reveal_timer
        cmpa #59
        bhi feedback_reveal_timer
        lda #24
        bra feedback_rows
feedback_reveal_timer
        lda #8
        ldb 6,x
        cmpb #8
        bhi feedback_rows
        adda #8
        cmpb #4
        bhi feedback_rows
        adda #8
feedback_rows
        sta FEEDBACK_ROWS
        lda 13,x
        sta FEEDBACK_VALUE
        lda 4,x
        sta FEEDBACK_POSE
        lda 1,x
        sta FEEDBACK_STATE
        ldd 20,x
        subd SCROLL_BYTE
        cmpd #$FFE8
        bge feedback_position
        addd #432
feedback_position
        cmpd #0
        lblt feedback_try_next
        cmpd #88
        lbgt feedback_try_next
        addb #8
        addb RING_BYTE
        stb FEEDBACK_BASE_X
        addb #4
        stb FEEDBACK_X
        lda #4
        sta FEEDBACK_LENGTH
        lda #64
        sta FEEDBACK_Y
        ldd #0
        std FEEDBACK_TEXT_PTR
        lda FEEDBACK_POSE
        cmpa #23
        bne feedback_begin
        ldd #feedback_unfair
        std FEEDBACK_TEXT_PTR
        lda #6
        sta FEEDBACK_LENGTH
        lda FEEDBACK_BASE_X
        sta FEEDBACK_X
feedback_begin
        clr FEEDBACK_CHAR
feedback_text
        ldb #50
        lda FEEDBACK_CHAR
        beq feedback_glyph
        cmpa #1
        bne feedback_decimal
        ldb #60
        bra feedback_glyph
feedback_decimal
        lda FEEDBACK_VALUE
        clrb
feedback_div10
        cmpa #10
        blo feedback_digit
        suba #10
        incb
        bra feedback_div10
feedback_digit
        sta FEEDBACK_UNITS
        lda FEEDBACK_CHAR
        cmpa #2
        beq feedback_tens
        ldb FEEDBACK_UNITS
feedback_tens
        addb #50
feedback_glyph
        ldx FEEDBACK_TEXT_PTR
        beq feedback_numeric
        ldb FEEDBACK_CHAR
        ldb b,x
feedback_numeric
        lda #8
        mul
        ldx #PHASE3_HUD_TABLE
        leax d,x
        lda ,x
        sta GIME_PAR+5
        ldu 1,x
        lda FEEDBACK_Y
        ldb FEEDBACK_X
        lbsr p3_address
        lda #8
        sta P3_ROW
        ldy #P3_ALPHA_MASK+128
        tfr x,d
        cmpb #252
        bhi feedback_font_row
feedback_font_fast_row
        ldb ,u+
        andb #$11
        ldb b,y
        comb
        andb FEEDBACK_COLOR
        stb ,x+
        ldb ,u+
        andb #$11
        ldb b,y
        comb
        andb FEEDBACK_COLOR
        stb ,x+
        ldb ,u+
        andb #$11
        ldb b,y
        comb
        andb FEEDBACK_COLOR
        stb ,x+
        ldb ,u+
        andb #$11
        ldb b,y
        comb
        andb FEEDBACK_COLOR
        stb ,x+
        leax -4,x
        lbsr p3_next_row
        dec P3_ROW
        bne feedback_font_fast_row
        bra feedback_font_advance
feedback_font_row
        pshs x
        lda #4
        sta P3_WIDTH
feedback_font_byte
        ldb ,u+
        andb #$11
        ldb b,y
        comb
        andb FEEDBACK_COLOR
        stb ,x
        tfr x,d
        incb
        tfr d,x
        dec P3_WIDTH
        bne feedback_font_byte
        puls x
        lbsr p3_next_row
        dec P3_ROW
        bne feedback_font_row
feedback_font_advance
        lda FEEDBACK_X
        adda #4
        sta FEEDBACK_X
        inc FEEDBACK_CHAR
        lda FEEDBACK_CHAR
        cmpa FEEDBACK_LENGTH
        lblo feedback_text
        lda FEEDBACK_STATE
        cmpa #5
        lbne feedback_done
        lda FEEDBACK_Y
        cmpa #64
        bne feedback_portrait
        ldd #feedback_wanted
        std FEEDBACK_TEXT_PTR
        lda #6
        sta FEEDBACK_LENGTH
        lda #72
        sta FEEDBACK_Y
        lda FEEDBACK_BASE_X
        sta FEEDBACK_X
        lbra feedback_begin
feedback_portrait
        ; Authentic portrait above the fallen body; no room-number row.
        ldb FEEDBACK_BASE_X
        addb #8
        lda #80
        lbsr p3_address
        ldu #PHASE3_HUD_TABLE+PHASE3_HUD_WANTED_POSTER_BACK*8
        lda ,u
        sta GIME_PAR+5
        ldu 1,u
        lda FEEDBACK_ROWS
        sta P3_ROW
        lbra PHASE3_COPY_PAPER
feedback_try_next
        dec FEEDBACK_REMAIN
        lbne feedback_scan
feedback_teller
        jsr [TELLER_RENDER_PTR]
        rts
feedback_done
        rts
feedback_unfair
        fcb 82,75,67,62,70,79
feedback_wanted
        fcb 84,62,75,81,66,65

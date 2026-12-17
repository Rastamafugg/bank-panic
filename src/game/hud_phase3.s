; Cached 80-cell HUD. Scroll highlights are bounded separately from full HUD work.
PHASE3_HUD_MOTION
        clr P3_HUD_STRIP_MODE
        lda #8
        sta P3_HUD_SCAN
        lda #1
        lbra hud3_budget
hud_phase3_draw
        clr P3_HUD_STRIP_MODE
        lda #80
        sta P3_HUD_SCAN
        lda #4
        tst COUNTER_DEFER
        beq hud3_full_budget
        lda #2
hud3_full_budget
        bra hud3_budget
hud_phase3_strip
        lda #1
        sta P3_HUD_STRIP_MODE
        lda #17
        sta P3_HUD_SCAN
        lda #3
hud3_budget
        sta HUD_BUDGET
        lda HUD_INDEX
        sta P3_HUD_START
hud3_next
        lbsr hud3_clean_cell
        lbcc hud3_advance
        clr HUD_CHANGED
        lda HUD_INDEX
        cmpa #80
        lbhs hud3_done
        sta P3_HUD_CURSOR
        cmpa #76
        lbhs hud3_center_fair
        cmpa #68
        lbhs hud3_skip_side
        cmpa #36
        lbhs hud3_dynamic
        ; Each door owns three cells. A direct (cell,door) lookup avoids
        ; repeated subtraction on every clean 68-cell scan.
        ldb #2
        mul
        ldx #hud3_door_cells
        leax d,x
        ldd ,x
        sta P3_HUD_GLYPH
        stb P3_HUD_TARGET
        ldx #PHASE3_HUD_DOOR_X_BYTES
        lda b,x
        sta HUD_X
        lda #PHASE3_HUD_NUMBER_Y
        sta HUD_Y
        lda P3_HUD_TARGET
        ldb #24
        mul
        ldx #DOOR_STATE
        leax d,x
        lda P3_HUD_GLYPH
        cmpa #1
        beq hud3_box
        cmpa #2
        beq hud3_warning
        lda P3_HUD_TARGET
        suba ACTIVE_DOOR_BASE
        bpl hud3_active_mod
        adda #12
hud3_active_mod
        cmpa #3
        blo hud3_active
        clrb
        bra hud3_number
hud3_active
        ldb #1
hud3_number
        lda P3_HUD_TARGET
        lsla
        pshs b
        adda ,s+
        clrb
        exg a,b
        lbra hud3_cell
hud3_box
        lda P3_HUD_TARGET
        inca
        cmpa BOMB_DOOR
        bne hud3_box_money
        ldd #PHASE3_HUD_BOX_BOMB
        lda GAME_TICK+1
        bita #8
        beq hud3_box_bomb_visible
        ldb #24
hud3_box_bomb_visible
        lda #PHASE3_HUD_BOX_Y
        sta HUD_Y
        clra
        lbra hud3_cell
hud3_box_money
        lbsr hud3_money_glyph
        tfr b,a
hud3_box_empty
        ldb #PHASE3_HUD_BOX_Y
        stb HUD_Y
        tfr a,b
        clra
        lbra hud3_cell
hud3_warning
        lda 16,x
        adda #26
        ldb #PHASE3_HUD_WARNING_Y
        stb HUD_Y
        tfr a,b
        clra
        lbra hud3_cell
hud3_dynamic
        cmpa #50
        bhs hud3_reaction
        suba #36
        cmpa #7
        bhs hud3_high_score
        ldx #SCORE_DIGITS
        ldb #20
        bra hud3_score
hud3_high_score
        suba #7
        ldx #HI_DIGITS
        ldb #92
hud3_score
        stb HUD_X
        pshs a
        lsla
        lsla
        adda HUD_X
        sta HUD_X
        puls a
        lda a,x
        adda #50
        tfr a,b
        clra
        clr HUD_Y
        lbra hud3_cell
hud3_reaction
        cmpa #54
        lbhs hud3_extra
        lda #53
        sta HUD_INDEX
        lbra hud3_advance
hud3_skip_side
        lda #75
        sta HUD_INDEX
        lbra hud3_advance
hud3_center_fair
        suba #76
        sta P3_TEMP
        lsla
        lsla
        adda #56
        sta HUD_X
        lda #40
        sta HUD_Y
        lda REACTION_DISPLAY
        sta P3_REACTION_VALUE
        tst REACTION_COUNT
        bne hud3_slot_numeric
        ldb P3_TEMP
        addb #PHASE3_HUD_FAIR_BLUE_0
        bra hud3_reaction_glyph
hud3_slot_numeric
        ldb #50
        lda P3_TEMP
        beq hud3_reaction_glyph
        cmpa #1
        bne hud3_hundredths
        ldb #60
        bra hud3_reaction_glyph
hud3_hundredths
        lda P3_REACTION_VALUE
        clrb
hud3_decimal
        cmpa #10
        blo hud3_digit
        suba #10
        incb
        bra hud3_decimal
hud3_digit
        lda P3_TEMP
        cmpa #2
        bne hud3_units
        addb #50
        bra hud3_reaction_glyph
hud3_units
        lda P3_REACTION_VALUE
hud3_mod10
        cmpa #10
        blo hud3_units_done
        suba #10
        bra hud3_mod10
hud3_units_done
        adda #50
        tfr a,b
hud3_reaction_glyph
        clra
        lbra hud3_cell
hud3_extra
        cmpa #59
        bhs hud3_time
        suba #54
        sta P3_TEMP
        lsla
        lsla
        adda #12
        sta HUD_X
        lda #PHASE3_TIME_BAR_Y
        sta HUD_Y
        lda P3_TEMP
        lsla
        adda #PHASE3_HUD_EXTRA_E_UNLIT
        ldb P3_TEMP
        cmpb EXTRA_COUNT
        bhs hud3_extra_unlit
        inca
hud3_extra_unlit
        tfr a,b
        clra
        lbra hud3_cell
hud3_time
        cmpa #60
        bhs hud3_time_label
        lda TIME_UNITS
        ldx #HUD3_CACHE_A
        tst BACK_OWNER
        beq hud3_time_owner
        ldx #HUD3_CACHE_B
hud3_time_owner
        cmpa 59,x
        lbeq hud3_advance
        tst P3_HUD_STRIP_MODE
        lbne hud3_yield
        ; The 448-byte time bar owns a fresh refresh. Scanning the preceding
        ; 59 cells plus painting the bar exceeds the calibrated cycle limit.
        lda P3_HUD_START
        cmpa #59
        lblo hud3_yield
        lda TIME_UNITS
        sta 59,x
        inc HUD_CHANGED
        lda #216
        ldb #60
        lbsr p3_address
        lda #8
        sta COMP_ROWS
hud3_time_row
        clrb
        lda COMP_ROWS
        cmpa #8
        beq hud3_time_border
        cmpa #1
        beq hud3_time_border
hud3_time_byte
        lda #$88
        cmpb TIME_UNITS
        blo hud3_time_color
        clra
hud3_time_color
        sta b,x
        incb
        cmpb #56
        blo hud3_time_byte
        bra hud3_time_next_row
hud3_time_border
        lda #$FF
hud3_time_border_byte
        sta b,x
        incb
        cmpb #56
        blo hud3_time_border_byte
hud3_time_next_row
        lbsr p3_next_row
        dec COMP_ROWS
        bne hud3_time_row
        lbra hud3_advance
hud3_time_label
        cmpa #64
        bhs hud3_easy
        suba #60
        sta P3_TEMP
        lsla
        lsla
        adda #40
        sta HUD_X
        lda #PHASE3_TIME_BAR_Y
        sta HUD_Y
        ldb P3_TEMP
        addb #PHASE3_HUD_TIME_FULL_08_216
        clra
        lbra hud3_cell
hud3_easy
        cmpa #65
        lbhs hud3_clock
        lda #34
        sta HUD_X
        lda #PHASE3_TIME_BAR_Y
        sta HUD_Y
        ldb #PHASE3_HUD_FONT_SPACE
        tst EASY_MODE_OPT
        beq hud3_easy_glyph
        ldb #PHASE3_HUD_FONT_E
hud3_easy_glyph
        clra
        std P3_HUD_GLYPH
        ldx #HUD3_EASY_CACHE_A
        tst BACK_OWNER
        lbeq hud3_compare
        ldx #HUD3_EASY_CACHE_B
        lbra hud3_compare
hud3_clock
        suba #65
        sta P3_TEMP
        lda #60
        sta HUD_X
        lda #8
        sta HUD_Y
        ldd #PHASE3_HUD_CLOCK_CLOSED
        tst P3_TEMP
        bne hud3_clock_face
        tst BOMB_DOOR
        beq hud3_clock_cache
        ldd #PHASE3_HUD_CLOCK_BIRD
        bra hud3_clock_cache
hud3_clock_face
        lda #24
        sta HUD_Y
        tst BOMB_DOOR
        bne hud3_clock_fuse
        lda P3_TEMP
        cmpa #2
        bne hud3_clock_idle
        ldx #CLOCK_CACHE_A+2
        tst BACK_OWNER
        beq hud3_clock_clear_digit
        ldx #CLOCK_CACHE_B+2
hud3_clock_clear_digit
        lda #$FF
        sta ,x
        lbra hud3_advance
hud3_clock_idle
        ldd #PHASE3_HUD_CLOCK_IDLE
        bra hud3_clock_cache
hud3_clock_fuse
        ldd BOMB_FUSE
        clr P3_COUNTER
hud3_fuse_hundreds
        cmpd #100
        blo hud3_fuse_remainder
        subd #100
        inc P3_COUNTER
        bra hud3_fuse_hundreds
hud3_fuse_remainder
        ldx #0
hud3_fuse_div10
        cmpd #10
        blo hud3_fuse_value
        subd #10
        leax 1,x
        bra hud3_fuse_div10
hud3_fuse_value
        tfr x,d
hud3_fuse_glyph
        lda P3_TEMP
        cmpa #1
        beq hud3_fuse_tens_glyph
        lda #64
        sta HUD_X
        bra hud3_fuse_add
hud3_fuse_tens_glyph
        ldb P3_COUNTER
hud3_fuse_add
        addb #PHASE3_HUD_FUSE_0
        clra
hud3_clock_cache
        std P3_HUD_GLYPH
        ldx #CLOCK_CACHE_A
        tst BACK_OWNER
        beq hud3_clock_owner
        ldx #CLOCK_CACHE_B
hud3_clock_owner
        ldb P3_TEMP
        abx
        lbra hud3_compare
hud3_cell
        std P3_HUD_GLYPH
        ldx #HUD3_CACHE_A
        tst BACK_OWNER
        beq hud3_owner
        ldx #HUD3_CACHE_B
hud3_owner
        ldb HUD_INDEX
        cmpb #76
        blo hud3_owner_live
        ldx #HUD3_FAIR_CACHE_A-76
        tst BACK_OWNER
        beq hud3_cache_index
        ldx #HUD3_FAIR_CACHE_B-76
        bra hud3_cache_index
hud3_owner_live
hud3_cache_index
        abx
hud3_compare
        lda P3_HUD_GLYPH+1
        cmpa ,x
        lbeq hud3_advance
        sta ,x
        inc HUD_CHANGED
        ldd P3_HUD_GLYPH
        lslb
        rola
        lslb
        rola
        lslb
        rola
        ldx #PHASE3_HUD_TABLE
        leax d,x
        lda ,x
        sta GIME_PAR+5
        ldu 1,x
        lda 5,x
        sta P3_WIDTH
        cmpa #4
        bls hud3_glyph_budget_ready
        ; Large door/clock cells exhaust this pass; four text digits still fit.
        lda #1
        sta HUD_BUDGET
hud3_glyph_budget_ready
        lda 6,x
        sta COMP_ROWS
        lda HUD_Y
        ldb #128
        mul
        addd #$2000
        addb HUD_X
        adca #0
        lbsr p3_packed_address
        lda P3_WIDTH
        cmpa #8
        beq hud3_glyph_eight_row
hud3_glyph_row
        lda P3_WIDTH
        cmpa #4
        bne hud3_glyph_wide
        ldd ,u++
        std ,x
        ldd ,u++
        std 2,x
        lbsr p3_next_row
        bra hud3_glyph_next
hud3_glyph_wide
        ldb P3_WIDTH
hud3_glyph_byte
        lda ,u+
        sta ,x+
        decb
        bne hud3_glyph_byte
        ldb P3_WIDTH
        negb
        sex
        leax d,x
        lbsr p3_next_row
hud3_glyph_next
        dec COMP_ROWS
        bne hud3_glyph_row
        bra hud3_advance
hud3_glyph_eight_row
        pulu d,y
        std ,x
        sty 2,x
        pulu d,y
        std 4,x
        sty 6,x
        lbsr p3_next_row
        dec COMP_ROWS
        bne hud3_glyph_eight_row

hud3_advance
        inc HUD_INDEX
        lda HUD_INDEX
        cmpa #80
        bhs hud3_done
        dec P3_HUD_SCAN
        beq hud3_yield
        tst HUD_CHANGED
        lbeq hud3_next
        dec HUD_BUDGET
        lbne hud3_next
hud3_yield
        orcc #1
        rts
hud3_done
        clr HUD_INDEX
        andcc #$FE
        rts



; Glyph caches are the authoritative HUD snapshots.
; Exact glyph checks avoid geometry and source setup for clean cells.
; No second cache: lifecycle invalidation of the existing glyph cache suffices.
hud3_clean_cell
        clr HUD_CHANGED
        lda HUD_INDEX
        cmpa #76
        blo hud3_clean_live_range
        ldb REACTION_DISPLAY
        tst REACTION_COUNT
        beq hud3_clean_blue_fair
        cmpa #78
        lbhs hud3_clean_slow
        ldb #50
        cmpa #76
        beq hud3_clean_fair_lookup
        ldb #60
        bra hud3_clean_fair_lookup
hud3_clean_blue_fair
        tfr a,b
        addb #PHASE3_HUD_FAIR_BLUE_0-76
hud3_clean_fair_lookup
        ldx #HUD3_FAIR_CACHE_A-76
        tst BACK_OWNER
        lbeq hud3_clean_cache_lookup
        ldx #HUD3_FAIR_CACHE_B-76
        lbra hud3_clean_cache_lookup
hud3_clean_live_range
        cmpa #50
        blo hud3_clean_regular
        orcc #1
        rts
hud3_clean_regular
        cmpa #36
        blo hud3_clean_door
        suba #36
        ldx #SCORE_DIGITS
        ldb a,x
        addb #50
        bra hud3_clean_compare
hud3_clean_door
        lsla
        ldx #hud3_door_cells
        ldd a,x
        sta P3_TEMP
        stb P3_HUD_TARGET
        lda #24
        mul
        ldx #DOOR_STATE
        leax d,x
        lda P3_TEMP
        beq hud3_clean_number
        cmpa #1
        bne hud3_clean_warning
        lda P3_HUD_TARGET
        inca
        cmpa BOMB_DOOR
        beq hud3_clean_bomb
        tst THEFT_FLASH_ACTIVE
        bne hud3_clean_money_flash
        ldb #24
        tst 7,x
        beq hud3_clean_compare
        incb
        bra hud3_clean_compare
hud3_clean_money_flash
        lbsr hud3_money_glyph
        bra hud3_clean_compare
hud3_clean_bomb
        ldb #PHASE3_HUD_BOX_BOMB
        lda GAME_TICK+1
        bita #8
        beq hud3_clean_compare
        ldb #24
        bra hud3_clean_compare
hud3_clean_warning
        ldb 16,x
        addb #26
        bra hud3_clean_compare
hud3_clean_number
        lda P3_HUD_TARGET
        suba ACTIVE_DOOR_BASE
        bpl hud3_clean_mod
        adda #12
hud3_clean_mod
        ldb P3_HUD_TARGET
        lslb
        cmpa #3
        bhs hud3_clean_compare
        incb
hud3_clean_compare
        ldx #HUD3_CACHE_A
        tst BACK_OWNER
        beq hud3_clean_owner
        ldx #HUD3_CACHE_B
hud3_clean_owner
        lda HUD_INDEX
        bra hud3_clean_cache_lookup
hud3_clean_cache_lookup
        cmpb a,x
        bne hud3_clean_slow
        andcc #$FE
        rts
hud3_clean_slow
        lda HUD_INDEX
        orcc #1
        rts

; Remainder and quotient of HUD_INDEX / 3 for the 36 door cells.
hud3_door_cells
        fcb 0,0,1,0,2,0,0,1,1,1,2,1
        fcb 0,2,1,2,2,2,0,3,1,3,2,3
        fcb 0,4,1,4,2,4,0,5,1,5,2,5
        fcb 0,6,1,6,2,6,0,7,1,7,2,7
        fcb 0,8,1,8,2,8,0,9,1,9,2,9
        fcb 0,10,1,10,2,10,0,11,1,11,2,11

; Door box flash selection is shared by the dirty-cell and clean-cell scans.
hud3_money_glyph
        ldb #24
        tst 7,x
        beq hud3_money_flash
        incb
hud3_money_flash
        tst THEFT_FLASH_ACTIVE
        beq hud3_money_done
        ldy #THEFT_FLASH_TIMER
        lda P3_HUD_TARGET
        tst a,y
        beq hud3_money_done
        lda GAME_TICK+1
        bita #8
        beq hud3_money_empty
        ldb #25
        rts
hud3_money_empty
        ldb #24
hud3_money_done
        rts

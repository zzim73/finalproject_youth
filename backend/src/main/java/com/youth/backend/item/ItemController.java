package com.youth.backend.item;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** 창구: 공고 보기. 로그인 없이 누구나 (SecurityConfig에서 열어 둠) */
@RestController
@RequestMapping("/api/items")
public class ItemController {
    private final ItemService items;

    public ItemController(ItemService items) {
        this.items = items;
    }

    @GetMapping("/{itemId}") // 주소의 {itemId} 자리에 온 값을 꺼내 쓴다
    public ItemResponse get(@PathVariable String itemId) {
        return items.get(itemId);
    }
}

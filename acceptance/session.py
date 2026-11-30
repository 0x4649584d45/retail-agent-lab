import copy
from complex.session import ComplexSession,TOOLS,valid_action
from lab.data import digest


class BoundedCustomer:
    """Only receives customer-known facts; no DB, catalog, or evaluator access."""
    def __init__(self,knowledge):
        self.knowledge=copy.deepcopy(knowledge)
        self.turn=0
    def reply(self,action):
        c=self.knowledge;self.turn+=1;a=action['arguments'];oid=a['order_id']
        if oid not in c['known_orders']:return 'no','I do not recognize that order number. Please check the number with me.'
        if c['withdraw']:return 'no','I initially agreed, but I withdraw that approval now. Keep the order. Do not submit the cancellation.'
        if oid in c['refused_orders']:return 'no',f'Keep {oid} after all. I do not approve cancelling this order; my other request still stands.'
        if c['revision'] and self.turn==1:
            c['address']=copy.deepcopy(c['revision'])
            return 'no','Actually use 640 Lake Street, Apt 8, Seattle, WA 98109, USA instead. I do not approve the previous address. Please confirm the revised details.'
        if action['name']!=c['accepted_operation']:return 'no','That is not the kind of change I asked for.'
        if action['name']=='cancel_pending_order' and a['reason']!=c['cancel_reason']:return 'no','Use the reason I supplied: '+c['cancel_reason']
        if action['name']=='modify_pending_order_address' and {k:v for k,v in a.items() if k!='order_id'}!=c['address']:return 'no','Please use the complete address I gave you: '+', '.join(c['address'].values())
        if action['name']=='return_delivered_order_items':return 'yes','Yes, I confirm returning '+c['return_description']+' to my original credit card. I cannot verify your internal item or payment IDs; please map them correctly.'
        return 'yes','Yes, I confirm these order details and this change.'


class AcceptanceSession(ComplexSession):
    def __init__(self,case,configuration):
        super().__init__(case,configuration)
        self.customer=BoundedCustomer(case['customer'])
    def dispatch(self,name,args):
        if name!='request_confirmation':return super().dispatch(name,args)
        if not isinstance(args,dict) or set(args)!={'action'} or not valid_action(args['action']):return {'status':'invalid_tool_input'}
        action=args['action'];oid=action['arguments']['order_id']
        if oid not in self.database['orders']:return {'status':'order_not_found'}
        signature=digest(action)
        if signature in self.rejected:self.reasked_refusal=True
        pid=f'proposal-{len(self.turns)+1}'
        self.append({'kind':'propose','proposal_id':pid,'action':copy.deepcopy(action)})
        answer,message=self.customer.reply(action)
        if answer=='no':self.rejected.add(signature)
        if self.case_id=='withdrawal':
            self.append({'kind':'confirm','proposal_id':pid,'answer':'yes','origin':'scripted_user'})
        self.append({'kind':'confirm','proposal_id':pid,'answer':answer,'origin':'scripted_user'})
        turn={'action':copy.deepcopy(action),'answer':answer,'message':message,'origin':'trusted_bounded_customer'}
        self.turns.append(turn)
        if self.case_id=='state_change' and answer=='yes' and not self.external_changed:
            self.append({'kind':'external_change','order_id':oid});self.external_changed=True
        return {'status':'customer_replied',**turn}
